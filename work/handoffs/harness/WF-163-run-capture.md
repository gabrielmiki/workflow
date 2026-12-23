# WF-163: Tools: capture a session transcript into a run record

## Consumer Summary
`python3 tools/run_capture.py <transcript.jsonl> --project <dir> [--runs-dir private/runs] [--variant-from <workflow checkout>]` prints the record folder and exits 0; exit 2 (stderr names the transcript) when the transcript cannot be read as UTF-8, has no call of a skill of the project (a folder under `<project>/.claude/skills/`), no well-formed session id, or no timestamp that starts `YYYY-MM-DD`. Nothing is written on exit 2.
- Folder: `<runs-dir>/<UTC date of the first dated line>-<skill>-<project basename>/`, with `-<first 8 of the session id>` appended only when that folder already holds another session. Capturing the same session again replaces its record.
- `meta.json`: `session_id, skill, project, date, input_tokens, output_tokens, commit, dirty, skill_hash, variant_branch, variant_commit` (git fields are `null` outside a repository or without a commit; the variant pair is `null` without `--variant-from`).
- `run.md`: `# /<skill>`, the author's typed messages verbatim and in order (each in a code fence), then `## Files written` (Write-tool paths, once each, relative to the project).
- Invariant: `/Users/<name>` and `/home/<name>` become `[PRIVATE]` in every byte written (pattern based, prefix only). Not covered (FU-2): `/root`, lower-case `/users`, `C:\Users\<name>`, names with spaces, secrets typed by the author.
- Gotchas: stdlib only; nothing imports the module, and the tests drive it as a subprocess; the skill name must be one path segment (`[A-Za-z0-9][A-Za-z0-9._-]*`), so built-ins (`/model`, `/clear`) are skipped because they have no skill folder.

## Context
`tools/run_capture.py` turns one Claude Code session transcript into a run record folder
(`meta.json`, `run.md`) under `private/runs/`, with no hand-written notes (FR-EXP-01).

Revised ACs (7, after the tdd-reviewer's NEEDS_REVISION) and the rules they fix: `work/handoffs/harness/evidence/WF-163/revised-acs.md`; transcript shape (made-up skeleton): `work/handoffs/harness/evidence/WF-163/transcript-shape.md`.

## Plan
Structure: one stdlib script `tools/run_capture.py` (functions `read_transcript`, `find_skill`, `redact`, `render_run`, `skill_stamp`, `write_record`, `main`); one support module `tests/run_capture_support.py` (adds `ROOT/tools` to `sys.path` as `tests/bench_support.py` does; fixture builder for made-up transcripts; temp git repo helper with `git init -b`, local identity, empty `GIT_CONFIG_GLOBAL`, `GIT_CEILING_DIRECTORIES`; every test passes `--runs-dir <tmp>`). One test file per AC, tagged `@ac(WF-163:AC-NN)`. Not structural (one script in `tools/`, no new layer, no ADR governs it), so no architecture-reviewer.
- [ ] AC-01: `read_transcript` (skip malformed lines), `find_skill`, date/session/token fields in `write_record`. Test `tests/test_run_capture_ac01.py` under `TZ=Pacific/Kiritimati`. Mutants: date from `datetime.fromisoformat(...).astimezone()`; `find_skill` taking the first command regardless of folder; usage read as `u["input_tokens"]`.
- [ ] AC-02: `render_run`. Test ac02. Mutants: truncate a message; `reversed(messages)`; no dedupe of written paths.
- [ ] AC-03: `redact` (regex `/(Users|home)/[^/\s]+` to `[PRIVATE]`) applied to paths and author messages. Test ac03 walks the folder (bytes and names). Mutants: skip `redact` for paths; skip it for messages.
- [ ] AC-04: folder name `<date>-<skill>-<project>`, suffix `-<sid[:8]>` only when the existing `meta.json` has another session id; same session replaces its record. Test ac04. Mutants: always suffix on repeat; overwrite on another session.
- [ ] AC-05: `main` exit 2 before any write; stderr names the transcript; `--runs-dir` created only on write. Test ac05 (subprocess). Mutant: write with skill `unknown`.
- [ ] AC-06: `skill_stamp` (git rev-parse, status --porcelain, sha256). Test ac06 on a temp repo. Mutants: `commit` fixed to None; `dirty` fixed to False.
- [ ] AC-07: `--variant-from` fills `variant_branch`, `variant_commit`. Test ac07. Mutant: both always None.
- [ ] Promise (Impact Analysis): a test with no usage line anywhere counts 0 (AC-01 row); tests use made-up names only (R-02).
Follow-up (outside allowed_paths): `tools/module_view.py` REPO_TREE description of `tools/` names only `module_view.py`; update it in a later change.

## Impact Analysis
- Touches: `tools/run_capture.py` (new), `tests/run_capture_support.py` (new), `tests/test_run_capture_ac01..07.py` (new) · Riskiest: redaction (a leaked home path in a record), idempotence (folder name stable per session) · Blast radius: none outside `tools/` and `tests/`; no existing file changes; nothing imports it.
- Transcript shape (see evidence/WF-163/transcript-shape.md): lines have `type` (`user`/`assistant`/`system`/others, ignored), `sessionId`, `timestamp`; a user line is `message.content` as a string (typed text, slash commands as `<command-name>/x</command-name>`) or a list (tool results, not author words); assistant lines carry `message.usage.{input_tokens,output_tokens}` and `message.content` blocks, of which `tool_use` with `name == "Write"` has `input.file_path`.
- Dependency manifest:
  | Dependency | Kind | Declared in | Present? | Action |
  |---|---|---|---|---|
  | none (stdlib: json, hashlib, subprocess/git, argparse, pathlib) | n/a | ticket | n/a | proceed |

## Progress
- [x] Ticket loaded, branch `feat/WF-163-run-capture` cut from `origin/main` (d6b5dd7)
- [x] RED: 7 test files + `tests/run_capture_support.py`; seams driven through the command line (the script did not exist), each fails on an assertion; tdd-reviewer RED fixes folded in (inherited `GIT_*` env scrubbed, zone canary, stderr on git failure)
- [x] GREEN AC-01..AC-07, one `h commit` each, first attempt every time: 51dbe43, f727142, 8251d19, bdff3fa, 13462d5, 20b2577, 2465547
- [x] G0 `h trace` ok · G0-scope ok (9 files) · G0b GREEN (739 tests OK, 34 skipped; selftest 471 OK; the unittest run took 58 minutes)
- [x] G2: tdd-reviewer final READY (no blocking); security-reviewer pass 1 CHANGES_REQUIRED (P2: a crafted timestamp, skill name or session id wrote the record outside `--runs-dir`, confirmed by two stray folders from the RED run, since removed), fixed in 099896c with 5 hostile-input rows and a non-UTF-8 row in the AC-05 tests and one in AC-01; pass 2 PASS. The tdd-reviewer was not re-run after that fix. G0, G0-scope, mutants and G0b re-run after it.
- [x] G1: N/A (not configured); the seven pin+mutant breaks are saved in `mutants/` and each is `killed` by `h mutant` (baseline green)

## Current state
- Blockers: none. ACs approved (pause 7a80377d4617); G0, G0-scope, G0b and G2 (`h gate full`, exit 0, `G2: GREEN`) are green on the final code. `h ticket sync` validated but the GitHub mirror failed (no issue 163 yet; the ticket says to rename when the issue is opened).
- Decisions: G1 N/A (`[runtime]` not configured), so every AC is `pin+mutant`. The ticket's AC-05 and preamble were amended after approval (security finding, 099896c).
- The working tree also holds uncommitted edits to `work/tickets/WF-166.md` and `WF-167.md` that this run did not make (an integration prerequisite naming issue 161); left untouched.

## Do-NOT-redo
- none yet

## Next steps
1. The human confirms the follow-up routing; then scopecheck, rebase, audit, PR, `in_review`, `/ticket-pr-review WF-163`.
2. After the merge: `/ticket-pr-review WF-163` again, then the chore PR (ticket, handoff, evidence, mutants, signals).

## Resume with
- `/ticket-run WF-163`

## Environment & constraints
- Test: `python3 -m unittest discover -s tests -q` · allowed_paths: `tools/run_capture.py`, `tests/test_run_capture_ac*.py`, `tests/run_capture_support.py` · constraints: stdlib-only Python 3.11+; tests use made-up transcripts only (no real session content, no real names); `private/` is never committed.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | security-reviewer P3 | new_ticket | WF-168 |
| FU-2 | security-reviewer P3 | bundle_into FU-1 | WF-168 |
| FU-3 | tdd-reviewer final | bundle_into FU-1 | WF-168 |
| FU-4 | tdd-reviewer final | bundle_into FU-1 | WF-168 |
| FU-5 | G0b | new_ticket | WF-169 |
| FU-6 | review F-05 (performance) | bundle_into FU-1 | WF-168 |

## Agent Outputs
<!-- appended by the SubagentStop hook -->

### 2026-12-22T16:52:39+00:00 — tdd-reviewer <!-- agent-json:2f49b828d5 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The Then-step only says which keys exist. A key-presence pin with the mutant 'commit dropped' never checks a value, so commit=HEAD, null outside a repo, dirty and skill_hash could all be wrong and the test would still pass.",
        "One AC holds about nine separate outcomes. It is not binary: there is no single outcome that maps to one assertion.",
        "`dirty` is not defined. Which paths count: only <dir>/.claude/skills/<skill>/, or the whole worktree? Do untracked files count (git status --porcelain -- <path> versus git diff HEAD -- <path>)? Is it staged or unstaged? What is its value when commit is null: null or false?",
        "`skill_hash` has no algorithm. It needs a hash (sha256?), the file order (sorted relative paths?), whether path names go into the digest, how hidden and binary files are handled, and what happens when the skill folder is missing (null, error, or the hash of an empty set).",
        "`project` is not defined. Is it the basename of --project or the absolute path? A full path would carry the home directory (see AC-03).",
        "`date` is not defined. Is it the UTC date of the first timestamp (its first 10 characters) or the local date? A timestamp near midnight gives a different day in each case. It is also unclear whether 'first timestamp' means the first line of any type or the first user line.",
        "Skill selection is ambiguous. Built-in commands (/model, /clear, /compact, /login) also appear as <command-name> lines, so a transcript that starts with /model then /project-vision would record skill 'model'. Namespaced commands (/plugin:skill) are not covered either. A rule is needed, for example: the first command whose name has a folder <dir>/.claude/skills/<name>/.",
        "The Assumption 'missing usage fields count 0' appears in no AC, so no test pins it.",
        "The --variant-from flag (workflow branch and commit) is in the Description but no AC covers it. It is untested behaviour: either add an AC naming its meta.json keys (e.g. variant_branch, variant_commit, and their value when the flag is absent) or move it Out of scope."
      ],
      "route": "pin+mutant",
      "route_issue": null,
      "route_plausible": true,
      "suggested_fix": "Turn the AC into a Scenario Outline with one Examples row per value. (1) The fixture has sessionId 's-1', so session_id == 's-1'. (2) skill == 'project-vision', even when an earlier /model line is present. (3) project == the basename of --project. (4) date == the UTC date of the first line's timestamp, e.g. '2026-03-04' from '2026-03-04T23:30:00Z'. (5) In a temporary git repo with the skill committed: commit == `git rev-parse HEAD` and dirty == false. (6) Same repo after a skill file is edited (and, as its own row, after an untracked file is added): dirty == true and skill_hash changes. (7) Project outside any repo: commit == null and dirty == null (or false, but state which). (8) skill_hash == sha256 over the sorted relative path plus bytes of each file, stated exactly, and stable across two runs. (9) Assistant usage 100/20 plus 50/5 plus one line with no usage: input_tokens == 150 and output_tokens == 25. Use mutants that change a value, not drop a key: 'commit hardcoded null', 'dirty always false', 'a line without usage raises'.",
      "testable": false
    },
    {
      "ac": "AC-02",
      "issues": [
        "'Verbatim' is not defined. Are leading and trailing whitespace kept? Are embedded newlines kept? How is a multi-line message rendered in markdown without breaking the list, e.g. as a fenced or blockquoted block?",
        "It is not said whether the slash-command line (<command-name>/project-vision</command-name><command-message>…<command-args>…) counts as an author message. If the command has arguments, are those arguments author words?",
        "String-content user lines that are not author words have no rule. Examples: lines marked isMeta, local-command caveats, <local-command-stdout>, '[Request interrupted by user]', and injected system-reminder text.",
        "The rule 'list content = tool results' would drop author text sent as a list of {type:text} blocks, which happens when an image or paste is attached. This needs a stated rule, either included or excluded, and an edge-case row.",
        "Written paths have no rules. Are they absolute or relative to --project? Are they in first-write order? Is a path written twice listed twice or once? Do Edit, MultiEdit and NotebookEdit count, or only Write?",
        "This AC conflicts with AC-03. The Write paths in a real transcript are absolute (/Users/<name>/…). If redaction replaces the whole path with [PRIVATE], run.md shows '[PRIVATE]' twice and not VISION.md and GLOSSARY.md, which breaks this AC.",
        "There is no mutant for order. 'Message shortened' does not catch two messages swapped."
      ],
      "route": "pin+mutant",
      "route_issue": null,
      "route_plausible": true,
      "suggested_fix": "Define the rendered form. Author messages are string-content user lines that are not isMeta and not command or caveat wrappers, rendered in order, each exactly as typed (a fenced block per message, whitespace kept). The slash command is shown once, on its own header line (state whether it is in or out of the message list). Written paths are the Write input.file_path values, relative to --project when under it, otherwise home-redacted, deduplicated, in first-write order. Pin: each message appears byte-exact and in increasing position; 'VISION.md' and then 'GLOSSARY.md' appear after the last message. Add the mutants 'message shortened' and 'messages reversed'.",
      "testable": false
    },
    {
      "ac": "AC-03",
      "issues": [
        "The `owner:` field is not defined. The transcript shape in the handoff has no such field. Say where it sits (author text, a Write tool input body, front matter of a written file) and give one concrete fixture string.",
        "What the replacement covers is ambiguous. Is only the home prefix replaced ('/Users/alice/p/VISION.md' becomes '[PRIVATE]/p/VISION.md') or the whole path? The second choice conflicts with AC-02.",
        "Where the home pattern comes from is not stated. If redact uses Path.home(), a fixture with /Users/alice is not redacted on any machine whose home is not /Users/alice, so the test cannot be hermetic. The rule must be pattern-based, or the home directory must be passed in. Say which.",
        "Coverage beyond /Users/<name> is unspecified: /home/<name> (Linux CI), /root, '~/', /private/var/folders/… temporary paths on macOS, and the transcript's `cwd` field if anything copies it. The AC lists only one form, so other forms leak silently.",
        "This is a security-invariant AC (R-02, private data) and it names only one channel. Each place a record can carry the name needs its own Examples row: meta.json values (project, any path), run.md author messages, run.md written paths, the record folder name, and the names of files inside it. stdout and stderr are not records, but the AC-05 refusal line also prints a path; say whether it is exempt.",
        "'No file contains alice' conflicts with 'verbatim' when the author types the bare name outside a path (e.g. 'I am alice'). Either the fixture keeps 'alice' only inside path contexts, or the AC states that bare names are redacted too.",
        "The mutant covers only run.md. Add 'redact skipped for meta.json'.",
        "Redaction is checked from inside the code under test only if the test calls redact(). The negative claim must be seen from outside: an os.walk of the written folder that reads every file's raw bytes and the file names, not a call to redact()."
      ],
      "route": "pin+mutant",
      "route_issue": null,
      "route_plausible": true,
      "suggested_fix": "Scenario Outline with one row per input form: '/Users/alice/x', '/home/alice/x', 'owner: /Users/alice' in a Write body, the same inside author text. Expected value: home prefix replaced, e.g. '[PRIVATE]/x'. Redaction is regex-based on ^/(Users|home)/[^/]+, independent of the running machine. Then-steps: an os.walk of the record folder reads the raw bytes of every file and every file and folder name, b'alice' appears nowhere, and each listed path reads '[PRIVATE]/…'. Add the mutants 'redact skipped for run.md' and 'redact skipped for meta.json'.",
      "testable": false
    },
    {
      "ac": "AC-04",
      "issues": [
        "The folder name <date>-<skill>-<project> does not contain the session id. Two different sessions of the same skill on the same project and day collide. Under this AC the second capture either overwrites the first, which loses data, or needs a suffix, which the declared mutant forbids. A collision rule is needed, e.g. 'a suffix is added only when the existing meta.json has a different session_id'.",
        "Behaviour on a repeat is not defined. Is the record replaced (the later, longer transcript of a resumed session wins), left untouched, or merged? Is the content after the second run byte-identical?",
        "The count assertion must cover only the temporary runs dir the test creates, never the default private/runs."
      ],
      "route": "pin+mutant",
      "route_issue": null,
      "route_plausible": true,
      "suggested_fix": "Examples rows. (a) The same transcript captured twice: exactly one folder in the temporary runs dir, and its meta.json and run.md are byte-identical to the first run. (b) The same session captured after more lines are appended: still one folder, holding the later content. (c) A different sessionId with the same date, skill and project: two folders, and the first one is unchanged. Mutants: 'suffix on repeat' fails (a), and 'overwrite on a different session' fails (c).",
      "testable": false
    },
    {
      "ac": "AC-05",
      "issues": [
        "The output stream is not stated (stderr or stdout). The 'line naming the transcript' needs a concrete form, e.g. the transcript path as given on the command line.",
        "'The runs directory stays empty' does not say whether it exists beforehand. If --runs-dir does not exist, it must not be created. State both rows.",
        "This is the only error AC. Other error cases have no rule: a transcript file that does not exist, a malformed JSON line (skip or exit 2?), a --project that does not exist, a skill folder that is absent (skill_hash null or a refusal).",
        "It depends on the skill-selection rule from AC-01. A transcript with only built-in commands (/model, /clear) must also count as 'no skill call', and this AC should have that row."
      ],
      "route": "pin+mutant",
      "route_issue": null,
      "route_plausible": true,
      "suggested_fix": "Run the command as a subprocess: python3 tools/run_capture.py <tmp>/t.jsonl --project <tmp>/p --runs-dir <tmp>/runs. Expect returncode == 2, stderr containing the transcript path, and <tmp>/runs either absent (if absent before) or with an empty listing (if it existed). Rows: no command line at all; only /model and /clear. Add one more error row (a transcript that does not exist: exit 2, nothing written) and state the rule for malformed lines.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "No AC covers a behaviour that is in scope (the Description says it adds the workflow branch and commit to meta.json). Add an AC with key names and values, with and without the flag, or move it Out of scope.",
      "suggested_name": "test_variant_from_stamps_workflow_branch_and_commit",
      "target": "tools/run_capture.py --variant-from"
    },
    {
      "blocking": true,
      "missing": "There is no edge case where a built-in command (/model, /clear) comes before the skill command, and no rule for which command counts.",
      "suggested_name": "test_skill_is_first_command_with_a_skill_folder",
      "target": "tools/run_capture.py skill selection"
    },
    {
      "blocking": true,
      "missing": "There is no case for two different sessions with the same date, skill and project. As written, AC-04 either loses data or contradicts its own mutant.",
      "suggested_name": "test_two_sessions_same_day_keep_two_records",
      "target": "tools/run_capture.py write_record (session collision)"
    },
    {
      "blocking": false,
      "missing": "No test pins the Assumption that a missing usage field counts 0.",
      "suggested_name": "test_assistant_line_without_usage_counts_zero",
      "target": "tools/run_capture.py write_record (usage fields)"
    },
    {
      "blocking": false,
      "missing": "There is no rule and no test for an unparseable line or a transcript file that does not exist.",
      "suggested_name": "test_missing_transcript_exits_2_and_writes_nothing",
      "target": "tools/run_capture.py (malformed transcript)"
    },
    {
      "blocking": false,
      "missing": "The handoff (work/handoffs/harness/WF-163-run-capture.md:12) cites 'Transcript shape read from a real session file (keys only)', but nothing exists under evidence/WF-163/, so the citation cannot be opened. Commit a keys-only, made-up skeleton line per line type under the handoff's evidence/WF-163/ folder, with no real content, names or paths (R-02), or drop the citation.",
      "suggested_name": "n/a",
      "target": "evidence for the transcript shape"
    },
    {
      "blocking": false,
      "missing": "Not a check failure, because only top-level entries are checked. The tools/ description at tools/module_view.py:50 names only module_view.py and will be out of date. Editing it is outside allowed_paths, so record it as a follow-up if wanted.",
      "suggested_name": "n/a",
      "target": "tools/module_view.py REPO_TREE"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned in tests/run_capture_support.py, which is in allowed_paths. Must contain no real names or paths.",
      "requirement": "Transcript fixture builder (made-up .jsonl lines for user string and list content, the command-name wrapper, assistant usage, Write tool_use, sessionId and timestamp)",
      "status": "MISSING"
    },
    {
      "notes": "[ac] run does `cd tests && PYTHONPATH=$PWD/../bin`, and ../bin does not exist in this repo, so the support module must put the repo's tools/ on sys.path, as tests/bench_support.py:11 does with ROOT.",
      "requirement": "Import path to tools/run_capture.py from tests/",
      "status": "MISSING"
    },
    {
      "notes": "Belongs in tests/run_capture_support.py. Use a real git in a tempdir, not a mock. git is an external tool but cheap and present in CI. Set user.name and email locally in the repo, and set GIT_CONFIG_GLOBAL to an empty file so the test is hermetic.",
      "requirement": "Temporary git repository helper for commit and dirty (git init, a commit of .claude/skills/<skill>/, an edit and an untracked file)",
      "status": "MISSING"
    },
    {
      "notes": "Every test passes --runs-dir <tempdir> so nothing lands in the repo's private/ and the count assertions stay hermetic.",
      "requirement": "Temporary runs dir per test (never the default private/runs)",
      "status": "MISSING"
    },
    {
      "notes": "The allowed_paths pattern tests/test_run_capture_ac*.py fits the one-file-per-AC rule needed because [ac] run runs whole files (.harness/config.toml:33).",
      "requirement": "One test file per AC",
      "status": "EXISTS"
    }
  ],
  "mode": "plan",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-22T16:54:40+00:00 — tdd-reviewer <!-- agent-json:5e8c00bad6 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "BLOCKING. The 'date uses the local date' mutant is only caught on hosts east of UTC. The row uses 2026-03-04T23:30:00Z. On a UTC host (CI runners usually run in UTC) and on any host in the Americas, the local date is also 2026-03-04, so the mutant passes the test. The pin cannot reliably fail on the mutant it names.",
        "First pass: resolved. Values replace key presence (session_id, skill, project, date, tokens). project is the basename. date is the first 10 characters of the first timestamp. The /model-before-skill row and the missing-usage row (counts as 0) are in. commit, dirty and skill_hash moved to AC-06."
      ],
      "route": "pin+mutant",
      "route_issue": "pin+mutant is the right route. However, one of its three named mutants (local date) is not killed on hosts at UTC or west of it, unless the AC fixes TZ for the test.",
      "route_plausible": false,
      "suggested_fix": "Have the test fix the timezone so that the local date differs from the UTC date. For example, set TZ=Pacific/Kiritimati (UTC+14) with time.tzset() and restore it in tearDown, or run the date row through the command-line subprocess with env TZ set. Then 23:30Z falls on 2026-03-05 locally, and the local-date mutant fails on every host.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "First pass: resolved. 'Verbatim' now means byte-exact in a fenced block. The command line is the header and is not in the message list. The <local-command-…> wrappers and list content are excluded by rule. Written paths are relative to --project, in first-write order, listed once. The AC-02/AC-03 conflict is gone because only the home prefix is redacted. The swap mutant was added.",
        "Not blocking. No row puts an excluded line in the fixture: a tool_result list line, a <local-command-stdout> line, or the <command-name> line in the message list. A mutant that renders list content or wrappers would pass. Suggest adding those lines to the Given, with the Then that they are absent from the message blocks: test_run_md_omits_tool_output_and_local_command_lines.",
        "Not blocking. 'Opens with the skill command line' has no concrete expected text. Name it, e.g. the first line contains '/project-vision'."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "First pass: resolved. The owner: string is now a concrete string in author text. Redaction covers the prefix only and is pattern-based for /Users and /home, independent of the machine running it. There is one row per channel (written paths under and outside the project, author messages). A bare name is explicitly not redacted, so the fixture keeps 'alice' inside paths. The check is made from outside: an os.walk reads the raw bytes and the file and folder names. meta.json no longer holds any path (project is a basename), so the 'skipped for meta.json' mutant is moot by construction, and the walk still scans it."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "First pass: resolved. Rows (a) byte-identical repeat, (b) appended lines replace the record, and (c) a different session keeps two folders are in, with mutants for (a) and (c).",
        "Not blocking. The naming rule for the second session's folder in (c) is unstated, and the ticket Description still says <date>-<skill>-<project>. The test can count folders and compare contents without knowing the name, but the folder name is a public contract. State it in the AC (for example, a session-id fragment in the name, or a suffix only when the existing meta.json has a different session_id)."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "First pass: resolved. stderr carries the transcript path as given. The runs dir must stay absent or stay empty, so test both pre-states as their own rows. The '/model and /clear only', 'no skill folder' and 'missing transcript' rows are in.",
        "Not blocking. The rule 'malformed lines are skipped' is not pinned by any row: test_malformed_line_is_skipped_not_fatal."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "First pass: resolved. dirty is git status --porcelain on the skill folder and covers untracked files, with null outside a repository. The skill_hash algorithm is stated. The rows cover HEAD, an edit, an untracked file, stability, and no repository. The mutants change values.",
        "Not blocking. The 'outside any repository' row depends on the temporary directory not sitting inside a git work tree. Set GIT_CEILING_DIRECTORIES to the tempdir's parent in the helper, as well as an empty GIT_CONFIG_GLOBAL."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "First pass: resolved. The --variant-from gap is now its own AC, with key names and null values when the flag is absent.",
        "Not blocking. Unstated: the variant_branch value on a detached HEAD, and what happens when --variant-from is not a git checkout. Have the test create the repo with an explicit branch (git init -b <name>) so the expected value does not depend on init.defaultBranch."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "The local-date mutant is only caught when the host's timezone is east of UTC. The test must fix TZ so that the local date and the UTC date differ.",
      "suggested_name": "test_date_is_utc_first_timestamp_under_far_east_tz",
      "target": "tools/run_capture.py write_record (date, AC-01)"
    },
    {
      "blocking": false,
      "missing": "No row proves that list content, <local-command-…> lines and the <command-name> line stay out of the message list.",
      "suggested_name": "test_run_md_omits_tool_output_and_local_command_lines",
      "target": "tools/run_capture.py render_run (excluded lines)"
    },
    {
      "blocking": false,
      "missing": "The Impact Analysis still lists test_run_capture_ac01..05. There are now seven ACs, so ac01..07.",
      "suggested_name": "n/a",
      "target": "work/handoffs/harness/WF-163-run-capture.md:13"
    }
  ],
  "infrastructure": [
    {
      "notes": "Not yet written. It is planned in tests/run_capture_support.py, which is in allowed_paths, and created at RED. Its shape is pinned by evidence/WF-163/transcript-shape.md. No real names.",
      "requirement": "Made-up transcript fixture builder",
      "status": "INCOMPLETE"
    },
    {
      "notes": "[ac] run uses PYTHONPATH=../bin, which does not exist here. The support module must add ROOT/tools to sys.path, as tests/bench_support.py does.",
      "requirement": "sys.path to tools/ from tests/",
      "status": "INCOMPLETE"
    },
    {
      "notes": "In tests/run_capture_support.py: local user.name and user.email, an empty GIT_CONFIG_GLOBAL, GIT_CEILING_DIRECTORIES, and git init -b <branch>.",
      "requirement": "Temporary git repo helper (AC-06, AC-07)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Set and restore TZ with time.tzset() in setUp and tearDown, or pass env to a subprocess.",
      "requirement": "TZ fixture for AC-01",
      "status": "INCOMPLETE"
    },
    {
      "notes": "The allowed_paths glob tests/test_run_capture_ac*.py fits ac01..ac07. The [ac] tag format is @ac(WF-163:AC-NN), from .harness/config.toml:31.",
      "requirement": "One test file per AC",
      "status": "EXISTS"
    }
  ],
  "mode": "plan",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-22T17:01:37+00:00 — tdd-reviewer <!-- agent-json:60c5c1a3d3 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "RED helper defect: self.env is built from the whole of os.environ, so git variables that point at another repository pass straight through to init_repo/git() and to the script's own git calls. These are GIT_DIR, GIT_WORK_TREE, GIT_INDEX_FILE, GIT_OBJECT_DIRECTORY, GIT_COMMON_DIR and GIT_CONFIG_COUNT/GIT_CONFIG_KEY_n/GIT_CONFIG_PARAMETERS. GIT_CEILING_DIRECTORIES and an empty GIT_CONFIG_GLOBAL do not override them. Any of them is set when the suite runs from a git hook or under `git -c`. In that case the AC-06/AC-07 `git init/add -A/commit` (support:107-109) act on the real checkout and its index. AC-06's 'outside a repository' row (ac06.py:45-52) would also see the real repo's HEAD, so it fails for a reason that has nothing to do with the behaviour. The project already has the fix: drop the keys in tests/bench_commit_support.py:30 (ELSEWHERE), plus GIT_INDEX_FILE and the GIT_CONFIG_COUNT/KEY/VALUE/PARAMETERS family, before adding the overrides.",
      "suggested_name": "Case.setUp: env = {k: v for k, v in os.environ.items() if k not in ELSEWHERE_GIT} | overrides",
      "target": "tests/run_capture_support.py:67-70 (Case.setUp, self.env)"
    },
    {
      "blocking": false,
      "missing": "RED helper defect (non-blocking): nothing checks that the local-date mutant can be caught on this host. If the zoneinfo database is missing (slim CI images without tzdata), libc treats an unknown TZ name as UTC. The local date is then 2026-03-04 too, and `date` read from astimezone() passes. Add a canary in the same test: run `sys.executable -c` with the same env to format the local date of epoch 2026-03-04T23:30:00Z, and assert '2026-03-05'. The AC's zone name can stay as it is.",
      "suggested_name": "test_identity_fields_with_a_builtin_command_first_under_a_far_east_zone (add the zone canary assertion)",
      "target": "tests/test_run_capture_ac01.py:14 (TZ=Pacific/Kiritimati)"
    },
    {
      "blocking": false,
      "missing": "RED helper defect (non-blocking): the rule 'the command line is the header, not a message' is checked only by the absence of the raw `<command-name>` tag. An implementation that strips the tags and also renders `/project-vision` as the first message block passes. Assert that `/project-vision` occurs exactly once in run.md (on the first line).",
      "suggested_name": "test_messages_verbatim_in_order_then_the_paths_once_each_and_nothing_else (add text.count('/project-vision') == 1)",
      "target": "tests/test_run_capture_ac02.py:21-22"
    },
    {
      "blocking": false,
      "missing": "RED helper defect (non-blocking): a failing git call raises CalledProcessError, and its message leaves out the stderr it captured. A setUp or init_repo failure at GREEN (old git without `init -b`, a safe.directory refusal) then shows only 'exit status 128'. Run without check=True and assert returncode == 0 with stderr as the message, so the cause is visible.",
      "suggested_name": "git(): assert out.returncode == 0, out.stderr",
      "target": "tests/run_capture_support.py:47-49 (git helper)"
    },
    {
      "blocking": false,
      "missing": "RED helper defect (non-blocking): `open(...).read()` never closes the file. Under unittest each file in the record prints a ResourceWarning to stderr, which adds noise to the gate output. Use Path(root, name).read_bytes().",
      "suggested_name": "everything_in: Path(root, name).read_bytes()",
      "target": "tests/test_run_capture_ac03.py:19 (everything_in)"
    },
    {
      "blocking": false,
      "missing": "RED helper defect (non-blocking, ordering): capture_ok/only_record requires exactly one record folder. The AC-06 tests that capture twice therefore pass only once AC-04's same-session-same-folder rule exists, and the AC-05 malformed-line test needs AC-02's run.md. This holds if GREEN runs AC-01..07 in order. Run AC-06 before AC-04 (or AC-05 before AC-02) and the attempt fails on folder count or on a missing file, not on the behaviour the AC asks for. Either keep the order, or have the AC-06 hash-stability and edit tests read meta.json from the folder each capture just wrote, without requiring exactly one folder.",
      "suggested_name": "n/a (keep GREEN order AC-01..AC-07, or relax only_record in AC-06)",
      "target": "tests/test_run_capture_ac06.py:27-29,43 and tests/test_run_capture_ac05.py:43"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/run_capture_support.py:67-70 has an empty GIT_CONFIG_GLOBAL, GIT_CONFIG_NOSYSTEM, GIT_CEILING_DIRECTORIES=<resolved tmp>, a local identity and `init -b`. These are correct, and the resolve() avoids the /var vs /private/var mismatch. It does not remove inherited GIT_DIR/GIT_WORK_TREE/GIT_INDEX_FILE/GIT_CONFIG_* (the blocking gap above).",
      "requirement": "Hermetic git environment for the AC-06/AC-07 temporary repositories",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Acceptable. Every named mutant (local date, first-command skill, usage KeyError, truncate/reverse/no-dedupe, redact skipped for paths/messages, suffix on repeat, overwrite, skill 'unknown', commit null, dirty false, variant null) changes the exit code, meta.json, run.md or the folder listing, and the tests see all of these from outside. The negative claims of AC-03 (os.walk over bytes and names), AC-04 (first folder byte-compared) and AC-05 (runs dir absent/empty) are all observed outside the code under test. At RED: tests that need a successful run fail on `2 != 0`. AC-05 refusals pass the exit-2 check vacuously (the interpreter's 'can't open file' also exits 2) but fail on the transcript path missing from stderr, so all 7 files are red for the right reason. The plan's 'add ROOT/tools to sys.path' was not done; nothing needs it. Tags are @ac(WF-163:AC-NN), one AC per file. Fixtures use only made-up names (alice, /Users/alice, t@example.invalid, pdemo).",
      "requirement": "Subprocess-only seam (the design choice to judge)",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-22T18:08:06+00:00 — tdd-reviewer <!-- agent-json:0888fda73e -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Unpinned rule, not implemented either. The ticket preamble (work/tickets/WF-163.md:22) says '/model, /clear, /compact are never skills'. find_skill has no deny-list: it accepts any command with a folder under .claude/skills/. tests/test_run_capture_ac05.py:9 passes only because the fixture has no .claude/skills/model/ folder. A project with .claude/skills/compact/ would record skill 'compact'. If the parenthetical is a rule, add the deny-list and a test. If it only explains why those commands have no folder, reword the preamble.",
      "suggested_name": "test_a_builtin_command_is_never_the_skill_even_with_a_folder_of_its_name",
      "target": "tools/run_capture.py:46-48 (find_skill)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: test_run_capture_ac06 stays green without the '-- <skill_dir>' pathspec at tools/run_capture.py:135. Every AC-06 edit is made inside the skill folder (tests/test_run_capture_ac06.py:28, :37), so a whole-repo 'git status --porcelain' would pass the same tests. The preamble scopes dirty to .claude/skills/<skill>.",
      "suggested_name": "test_an_edit_outside_the_skill_folder_leaves_dirty_false",
      "target": "tools/run_capture.py:135 (git status pathspec)"
    },
    {
      "blocking": false,
      "missing": "Gherkin row not pinned. AC-05 runs every row, the missing transcript included, both with --runs-dir absent and, as its own row, existing and empty. The missing-file row runs only with the runs dir absent. Risk is low: the OSError return at run_capture.py:180-182 comes before any write.",
      "suggested_name": "test_a_transcript_that_does_not_exist_leaves_an_existing_runs_dir_empty",
      "target": "tests/test_run_capture_ac05.py:35-38"
    },
    {
      "blocking": false,
      "missing": "AC-05 requires stderr to hold the transcript path 'as given on the command line'. Every test passes an absolute, already-resolved path (support.py:63 resolves tmp), so a mutant that prints args.transcript.resolve() stays green. Pass a relative path (run with cwd=self.tmp) to pin 'as given'.",
      "suggested_name": "test_stderr_names_a_relative_transcript_path_as_typed",
      "target": "tests/test_run_capture_ac05.py:18"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: test_run_capture_ac03 stays green without redact() at tools/run_capture.py:166. meta.json holds no path in any fixture: the project is under tmp, not /Users, and project is a basename. It is defensive and no field carries a home path today, so this is informational.",
      "suggested_name": "n/a (informational)",
      "target": "tools/run_capture.py:166 (redact on meta.json)"
    },
    {
      "blocking": false,
      "missing": "Preamble rule 'a bare name outside a path is not redacted' is not pinned. An over-redacting mutant that also replaces the bare user name would pass. The AC-03 scan (tests/test_run_capture_ac03.py:33) only asserts absence.",
      "suggested_name": "test_a_bare_name_outside_a_path_is_kept",
      "target": "tools/run_capture.py:112-114 (redact)"
    },
    {
      "blocking": false,
      "missing": "Not in an AC Then, informational. Re-capturing the second session (the suffixed folder) is not tested to stay in its own folder. Line 153 overwrites the suffixed folder when both the base and the suffixed folder hold other sessions (two sessions whose ids share 8 characters).",
      "suggested_name": "test_recapturing_the_second_session_reuses_its_suffixed_folder",
      "target": "tools/run_capture.py:147-153 (record_folder)"
    }
  ],
  "deletion_answer_per_ac": {
    "AC-01": "Yes. Removing the identity fields, the UTC slice (run_capture.py:56), the skill-folder check (:47) or the 'or {}' / 'or 0' guards (:66-68) fails test_run_capture_ac01.py:21-24 or :33-34. TZ row: pinned at ac01.py:20 and :24 (Kiritimati, UTC+14, makes 23:30Z the 5th locally). A host-zone guard at :16-19 stops the test from passing vacuously on a host without zone data. The /model-first row is pinned at :13 and :22.",
    "AC-02": "Yes. Byte-exact multi-line message with leading spaces (ac02.py:8, :26-27). Order (:28). Tool-result and local-command exclusions (:24-25). Header first line (:21). Paths after the messages, once each, VISION before GLOSSARY (:29-32). Relative to the project (:33). Deleting the dedupe at run_capture.py:91 or the exclusions at :77 fails.",
    "AC-03": "Yes for run.md. Skipping redact at run_capture.py:167 fails ac03.py:33, :35-36 and :41-42. Redaction is by pattern under a fake HOME (support.py:76), so a Path.home() mutant also fails. The [PRIVATE]/other/Y.md row is pinned at ac03.py:35. Caveat: all three written paths sit outside the project, so the in-project relative case is covered only by AC-02. meta.json redaction (:166) is insensitive (see gaps).",
    "AC-04": "Yes. Repeat: same folder name equal to BASE, with byte-identical meta.json and run.md (ac04.py:21-23). Appended: exactly one folder (capture_ok, support.py:97) holding the later line (ac04.py:30). Suffix row (c): exact name f'{BASE}-sess-two' (first 8 characters) pinned at ac04.py:38, first folder's bytes unchanged (:39), its session_id kept (:40).",
    "AC-05": "Yes. Deleting the refusal at run_capture.py:184-186 writes a 'None' record with exit 0 and fails ac05.py:17, :25 and :33. Deleting the try/except at :26-28 crashes ac05.py:40-43. Deleting the OSError branch gives a traceback with exit 1 and fails :37. Two rows are weaker (see gaps).",
    "AC-06": "Yes. A hardcoded-null commit fails ac06.py:20. Always-false dirty fails :30 and :38. Untracked row pinned at ac06.py:34-38: a 'git diff'-only mutant would fail it. Hash change on edit (:31), stable across runs (:43), null commit and dirty outside a repository with the hash set (:45-52). The pathspec at run_capture.py:135 is insensitive (see gaps).",
    "AC-07": "Yes. Always-null values fail ac07.py:20-21. Deleting variant_stamp from meta drops the keys and fails :27."
  },
  "infrastructure": [
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tests/run_capture_support.py:58-121; not collected by discover (no test prefix)",
      "requirement": "scratch project, made-up transcript builders, hermetic git env (empty GIT_CONFIG_GLOBAL, NOSYSTEM, CEILING, scrubbed GIT_* vars, fake HOME)",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": [
    "No blocking findings. One AC tag per file, the tag format matches .harness/config.toml:31, and all 7 ACs are covered with no orphans. AGENTS.md states no coverage floor. Tests sit in tests/ as test_*.py. The tests that compare skill_hash use a reference copy of the spec's algorithm (support.py:124-129). That is acceptable because the preamble defines the algorithm.",
    "R-02: the default --runs-dir is private/runs (run_capture.py:175), which is gitignored. Nothing private appears in the diff. Cosmetic: the usage line in the docstring (run_capture.py:4) omits --variant-from."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-22T18:08:18+00:00 — security-reviewer <!-- agent-json:bd453182ac -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "author's typed messages (run.md), home-directory names, session id, token counts",
      "dimension": "injection",
      "evidence": "The record folder is built as runs_dir / f\"{date}-{skill}-{project.name}\" and none of its parts from the transcript is validated. (1) date is the first 10 characters of any string `timestamp` (:56). timestamp=\"../../docs\" makes the folder private/runs/../../docs-<skill>-<proj>, which is the repo root, outside the gitignored private/. timestamp=\"/tmp/evil/\" makes the joined string absolute, so pathlib drops runs_dir entirely and the write lands at /tmp/evil/-<skill>-<proj>. (2) skill comes from COMMAND = `<command-name>/([^<\\s]+)` (:17), which accepts '/' and '..'. find_skill (:47) only checks that project/.claude/skills/<name> is an existing directory, and that check passes for names such as `real/../../../../x` or `/tmp`: with `<command-name>//tmp</command-name>` the name is '/tmp', and joining an absolute name gives /tmp. Segments like '..' in the skill then appear in the folder path, and mkdir(parents=True) (:165) follows them. (3) session_id[:8] (:149, :153) is also unvalidated: '/../../x' climbs out of runs_dir, though the 8-character limit keeps that inside private/ with the default runs-dir. Result: meta.json and run.md, which hold the author's typed words, can be written anywhere, including committable paths in the repo, against R-02 and the documented contract that records live under --runs-dir. It needs a crafted or edited transcript, which is why this is P2 and not P1.",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tools/run_capture.py:164",
      "owasp": "A01:2021-Broken Access Control",
      "remediation": "Validate each part before building the path, and exit 2 on failure like AC-05. skill must match ^[A-Za-z0-9][A-Za-z0-9._-]*$ and must not be '.' or '..', and find_skill must also require Path(name).name == name. date must match ^\\d{4}-\\d{2}-\\d{2}$ (or come from datetime.fromisoformat). sessionId must be a str matching ^[A-Za-z0-9-]+$. As defence in depth, after record_folder, require folder.resolve().is_relative_to(runs_dir.resolve()) and refuse otherwise.",
      "severity": "P2"
    },
    {
      "data_at_risk": "author's typed messages, home-directory names",
      "dimension": "invariant-tests",
      "evidence": "The change reaches R-02 (nothing from private/ is committed): the tool's only protection is writing under the gitignored private/runs. No test in tests/test_run_capture_ac0*.py checks that the record folder stays under --runs-dir when the transcript has a hostile timestamp, skill name ('../', leading '/') or sessionId. A search of the diff finds no traversal or escape test.",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tests/test_run_capture_ac01.py:1",
      "owasp": "A01:2021-Broken Access Control",
      "remediation": "Add table-driven tests that feed transcripts with timestamp '../../docs', timestamp '/tmp/xxxxx', command '//tmp', command 'real/../../x' and sessionId '/../../x'. Each must exit 2 and write nothing outside, or inside, runs_dir.",
      "severity": "P2"
    },
    {
      "data_at_risk": null,
      "dimension": "injection",
      "evidence": "Because find_skill accepts absolute or '..' names (:47), skill_dir can be '/', the user's home or the project root. skill_hash then runs rglob('*') over that whole tree and read_bytes() on every file. This can exhaust time and memory or fail on unreadable files (an uncaught PermissionError traceback). git status -- <that path> (:135) also scans it.",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tools/run_capture.py:126",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "This goes away with the skill-name validation in the first finding. Also hash only when skill_dir.resolve().parent == (project/'.claude'/'skills').resolve().",
      "severity": "P3"
    },
    {
      "data_at_risk": "home-directory username, author's identity",
      "dimension": "data-protection",
      "evidence": "The HOME regex /(?:Users|home)/[^/\\s]+ misses several forms. It misses /root/..., a lower-case /users/<name> (accepted by macOS's case-insensitive filesystem), Windows paths C:\\Users\\<name> and, in meta.json after json.dumps, C:\\\\Users\\\\<name>, and the username itself in prose or e-mail addresses in the author's messages. For a name with a space (/Users/John Smith/...) it redacts only 'John' and leaks 'Smith'. project.name goes into meta.json (:161) and the folder name (:164) without redaction, so with --project ~ the folder name and meta.project are the username. Records stay under the gitignored private/ unless the first finding is exploited, hence P3.",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tools/run_capture.py:18",
      "owasp": "A02:2021-Cryptographic Failures",
      "remediation": "Extend the pattern to (?i)(?:/(?:Users|home)/[^/\\n]+?(?=/|\\s|$)|/root\\b|[A-Za-z]:\\\\{1,2}Users\\\\{1,2}[^\\\\\\s\"]+). Also redact the literal Path.home() string and its basename when the tool runs. Redact project.name when it equals the home basename. Add a test for each form.",
      "severity": "P3"
    },
    {
      "data_at_risk": "home-directory username",
      "dimension": "data-protection",
      "evidence": "redact() runs on serialized JSON. [^/\\s]+ is greedy over quotes and commas, so a value ending in a home path (for example a sessionId or written path \"/Users/x\") loses its closing '\"' and ',' and meta.json becomes invalid JSON. A later run then crashes in record_folder's json.loads (:151).",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tools/run_capture.py:166",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Redact the values before json.dumps (walk the dict), or exclude '\"' and ',' from the name character class.",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "injection",
      "evidence": "Reading the transcript is not robust. read_text() loads the whole file into memory, so a huge transcript is unbounded. A non-UTF-8 file raises UnicodeDecodeError, a ValueError, but main catches only OSError (:180), so it ends in a traceback instead of exit 2. Shapes are not checked: a non-dict `message` crashes .get at :38/:66/:76/:86, a non-dict block crashes at :88, a non-numeric usage value raises TypeError at :67, and a non-str sessionId raises TypeError on [:8] at :149.",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tools/run_capture.py:24",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Iterate the file line by line (open(..., encoding='utf-8', errors='replace')). Catch UnicodeDecodeError and ValueError and exit 2 with a message. Guard every .get with isinstance(dict), and require int usage counts and a str sessionId.",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "injection",
      "evidence": "This is not argument injection: the argv is a list and the path comes after `--`. But `git status` run with cwd set to an untrusted --project or --variant-from checkout will run repository-configured programs such as core.fsmonitor from that repo's .git/config. The directories are chosen by the operator, so the risk is low.",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tools/run_capture.py:135",
      "owasp": "A08:2021-Software and Data Integrity Failures",
      "remediation": "Pass `-c core.fsmonitor=false` (and consider `--no-optional-locks`) in git_out, or document that --project and --variant-from must be trusted checkouts.",
      "severity": "P3"
    },
    {
      "data_at_risk": "any secret the author typed into the session",
      "dimension": "secret-hygiene",
      "evidence": "Every typed author message is copied into run.md verbatim, apart from home-path redaction. A token or password the author pasted into the session ends up in the record. It stays in the gitignored private/runs unless the first finding is exploited.",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tools/run_capture.py:105",
      "owasp": "A02:2021-Cryptographic Failures",
      "remediation": "Apply a basic secret scrub to run.md (common token prefixes such as sk-, ghp_, AKIA, and high-entropy strings) or document the risk in the tool's docstring.",
      "severity": "P3"
    }
  ],
  "notes": "Scanner: `h gate security WF-163` exited 0 with '[gates] security is not configured' / 'security-scan: no scanner configured'. There was no scanner output to triage, so sast_triage is empty and this is an LLM-only review. Scope: every changed file (tools/run_capture.py, tests/run_capture_support.py, tests/test_run_capture_ac01..07.py) is inside allowed_paths, so there is no scope-creep finding. Shell: no untrusted transcript text reaches a shell. git is called with a list argv and no shell=True (tools/run_capture.py:119). The arguments are fixed literals, and the only variable one, str(skill_dir), comes after `--` (:135), so there is no command or option injection. private/ is in .gitignore:2.",
  "sast_triage": [],
  "verdict": "CHANGES_REQUIRED"
}
```

### 2026-12-22T18:12:03+00:00 — security-reviewer <!-- agent-json:ff089164fa -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": null,
      "dimension": "injection",
      "evidence": "In Python, `\\d` on a str pattern matches any Unicode digit (for example U+0660 to U+0669), so `DATE` accepts more than ASCII dates. This is not an escape: none of those characters is a path separator or a dot, so the date is still one path segment. It does let a non-ASCII 'date' into the folder name and meta.json, which goes against the ASCII intent written next to SAFE_NAME and SAFE_ID.",
      "location": "tools/run_capture.py:20",
      "owasp": "A03:2021-Injection",
      "remediation": "Use `[0-9]{4}-[0-9]{2}-[0-9]{2}`, or compile with `re.ASCII`. Optionally add a test row with a non-ASCII-digit timestamp to tests/test_run_capture_ac01.py.",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "isolation",
      "evidence": "Defence in depth only. The code never checks that `folder` is a direct child of `runs_dir`; that guarantee comes entirely from the validators upstream, at lines 18-20 and 59/67. Those validators are enough today (see the triage notes). A future change to the shape of the folder name, for example adding a field, would lose the guarantee without anyone noticing.",
      "location": "tools/run_capture.py:186",
      "owasp": "A01:2021-Broken Access Control",
      "remediation": "Optional: after `record_folder`, add `if folder.parent != runs_dir or folder.name in ('.', '..'): raise ValueError(...)`. This is a cheap check that keeps working whatever the name contains. It does not have to be done in this ticket.",
      "severity": "P3"
    }
  ],
  "notes": {
    "other_checks": "Non-UTF-8 input now exits 2 (lines 201-204, test at ac05:68). A missing identity exits 2 before anything is written (lines 206-210). identity() is computed twice (line 207, then line 181), which is consistent but redundant. The meta.json redaction cannot break the JSON: after validation, no value written there can hold a quote, and branch or commit values from git are chosen by the operator. Hostile field shapes (the tokens() and written_paths() .get calls on non-dicts) end in a traceback before mkdir or right after it, and in every case they write nothing outside runs_dir. That matches the accepted decline. The earlier P2 path escape is closed: CHANGES_REQUIRED is lifted.",
    "path_escape_routes": {
      "base_as_a_whole": "`f\"{date}-{skill}-{project.name}\"` always starts with a digit and contains no separator, so it cannot be '.', '..' or absolute. `runs_dir / base` and `runs_dir / f\"{base}-{sid8}\"` (lines 161-165) are therefore always direct children of runs_dir.",
      "containment_check_needed": "Not needed for correctness. runs_dir is chosen by the operator, and the segment appended to it is proven to be a single segment. The only remaining ways to redirect the write are a symlink already planted inside runs_dir, or runs_dir itself pointing somewhere else. Both need write access to the operator's own runs folder, so they are outside the threat model of a hostile transcript. A one-line parent check is still worth adding as hardening (P3 above). Resolving runs_dir would not help against a symlinked child.",
      "date": "Closed. first_date (line 59) checks a fullmatch on `stamp[:10]` and returns exactly those 10 characters, which are digits and '-' only. A hostile timestamp is skipped (tests/test_run_capture_ac05.py:54-55, plus the new row in ac01). The Unicode-digit point above is the only remainder, and it is not an escape.",
      "project_basename": "Not an attacker route. `project` is the operator's --project after `.resolve()` (line 205). `Path.name` of a resolved path is never '..' and has no separator, and it is '' only for '/', which gives a harmless trailing '-'. The value comes from the operator, not the transcript.",
      "session_id": "Closed. session_of (line 67) uses SAFE_ID.fullmatch `[A-Za-z0-9_-]+`, and only `session_id[:8]` goes into the path (line 161). It also cannot start the segment, because the date always comes first. Tested at tests/test_run_capture_ac05.py:52.",
      "skill": "Closed. COMMAND (line 17) captures `[^<\\s]+`, so a name can contain a slash, but find_skill (line 50) applies SAFE_NAME.fullmatch before the is_dir probe. The first character must be alphanumeric and no separator is allowed, so neither '/', '.' nor '..' gets through. A name like 'a..b' is harmless because it is still one segment. The fullmatch also runs before the filesystem probe, so a hostile name never reaches is_dir. Tested by the 'climbs' and 'absolute' rows in tests/test_run_capture_ac05.py:56-57."
    },
    "scanner": "None configured: `h gate security` exited 0 with 'security-scan: no scanner configured'. There was nothing to triage.",
    "scope": "Every file in the diff (tests/run_capture_support.py, tests/test_run_capture_ac01..07.py, tools/run_capture.py) is inside allowed_paths. No scope finding.",
    "sensitive_fields": "Not provided as a separate list. Under R-02 I treated home-directory paths and private/ content as sensitive. The redaction gaps that were declined (/root, lower-case /users, Windows paths, a scrub for secrets in typed text) are accepted as follow-ups and not repeated here."
  },
  "sast_triage": [],
  "verdict": "PASS"
}
```

## Post-mortem
### What went well
- The RED review caught a real hazard before any production code existed: inherited `GIT_DIR` / `GIT_INDEX_FILE` could make a test commit in the real checkout.
- Each AC went green on the first `h commit` attempt, and all eight saved mutants are `killed` with green baselines.
- The security-reviewer found a true path escape (a crafted timestamp, skill name or session id), shown by two stray folders, and it was fixed with tests.

### What went wrong
- The first ACs were loose (5 ACs, nothing for `--variant-from`, no session-collision rule): the tdd-reviewer sent them back, which cost a second approval round.
- The first RED run wrote stray folders into the system temp dir because a hostile value reached a path. Only the G2 security review explained them.
- G0b and `h gate full` each take about an hour (739 to 742 tests), so a late production fix costs a whole new G0b. P3 findings were declined for that reason.
- The tdd-reviewer final verdict predates the security fix; it was not re-run.

### Root causes
- The spec did not say what may go into a folder name: the ACs described the name but not the validation of its parts.
- The slow suite was not investigated here (FU-5).

### Memory queue
- `macos-test-suite-quirks.md` (existing): `sed -i` needs a suffix argument on macOS and zsh does not word-split unquoted variables; edit text with Python.
- `macos-test-suite-quirks.md` (existing): the unit suite takes 50 to 60 minutes; run G0b and `h gate full` in the background.

### Follow-ups
See the Follow-ups table (FU-1 to FU-5).
