# WF-124: Guard: outside-repo scope_block records keep the home path

## Consumer Summary
- `guard.redact_home(path)` (in `template/.harness/bin/commands/hooks/guard.py`): the home written as `~`, also in Claude Code's dashed folder form (`-~`); only a whole home; raw text, no resolve. `block_detail` uses it for `outside_repo` paths, so the committed `scope_block` signal no longer holds the home path or the username. The refusal message on stderr stays raw (the agent's).
- The home is `HOME`, or the account's passwd home when `HOME` is unset or empty (owner's choice); a relative home or `/` names nobody.
- `main` records a refusal inside a `try`: a failure while recording never turns a refusal into a crash (which Claude Code treats as allow).
- Not covered (routed to #111, FU-1..3): other spellings of the home, a `HOME` that differs from the passwd home, older handoffs already holding the username. The scratchpad layout is #150.

## Context
Issue #124 (a defect, from WF-100's close). `template/.harness/bin/commands/hooks/guard.py` `block_detail` returns the raw
path of a write refused as `outside_repo`; `_emit_block` puts it in a `scope_block` signal, and
`work/signals/signals.jsonl` ships in every chore PR. A refused write under the user's home therefore commits the home
path, and with it the username. Past records were redacted to `~/` by hand (4 `outside_repo` records on main today:
two `~/.claude/jobs/…`, two `/tmp/claude-1000/s/<n>/scratchpad/…`). The owner will make the repository public (#111),
so new records must stop adding the home path.

Also found: Claude Code names its per-project temp folders after the working directory with `/` made `-`
(`/tmp/claude-<uid>/-home-<user>-GitHub-workflow/…`). That form carries the username too, outside `$HOME`.

The issue's comment FU-4 (from WF-110: the guard refuses the Write tool in the session's own scratchpad because Claude
Code changed its scratchpad layout) is a different defect: see the approval question.

## Terms
- *home*: `$HOME` without its trailing `/`. When `HOME` is unset or empty, the account's home from the password
  database (`pwd.getpwuid(os.getuid()).pw_dir`) is used instead (option A of the approval question). A `HOME` that is
  not absolute, or is made only of `/`, means no home: nothing is replaced, and there is no fallback (checked before the
  trailing `/` is stripped). Read when the block is recorded, not at import.
- *dashed home*: the home with every character that is not an ASCII letter or digit made `-`, as Claude Code names its
  folders (evidence: `evidence/WF-124/claude-folder-naming.txt`, a redacted listing: a space, a `_` and a `/` each
  become `-`, and `/tmp/claude-1000/-home-…` becomes `-tmp-claude-1000--home-…`). Made-up examples: `/home/jo doe` →
  `-home-jo-doe`, `/home/john.doe` → `-home-john-doe`.
- *the rule*, applied to the raw `file_path` text (no resolve, no normalisation, case-sensitive):
  1. every occurrence of the home followed by `/` or the end of the text becomes `~`;
  2. then every occurrence of the dashed home preceded by the start of the text, `/` or `-`, and followed by `-`, `/`
     or the end of the text, becomes `-~`.
- *recorded path*: `detail.path` of the one new `scope_block` line in `work/signals/signals.jsonl`, read as raw text.
  `<T>` is a temp folder made apart from the repository root, and `<h>` = `<T>/home/zq7user`.
  That line is the only committed channel the guard writes (`_emit_block`); the refusal message on stderr goes to the
  agent and stays raw. Tests use `<h>` = `<temp dir>/home/zq7user`, so `zq7user` is a username found nowhere else.
- A path written with `~` never reaches the rule: `rel_path` makes `~/x` repo-relative, not `outside_repo`.

## Acceptance criteria (approved 2026-12-15, pause 708f29aa85c6, A/A)
### AC-01: A refused write under the home is recorded with `~` (security invariant)
Given an armed ticket, `HOME=<h>`, and `SCRATCH_BASE` rebound to a temp folder (as `GuardCase` does)
When the guard hook (`guard.main`, payload on stdin, `session_id` "other") refuses a write outside the repository
| tool | file_path | recorded path |
| Write | `<h>/.claude/jobs/x/tmp/a.py` | `~/.claude/jobs/x/tmp/a.py` |
| Edit | `<h>/notes.md` | `~/notes.md` |
| MultiEdit | `<h>/a/b.py` | `~/a/b.py` |
| Write | `<h>` | `~` |
| Write | `<h>/.claude/projects/<dashed h>-GitHub-x/memory/m.md` | `~/.claude/projects/-~-GitHub-x/memory/m.md` |
Then the line's `detail.path` is the row's recorded path, its `detail.reason` is `outside_repo`, and the raw line text
contains neither `<h>` nor `zq7user`.
Seam: `guard.main(stdin)`; the signal file read as text.

### AC-02: Claude Code's dashed form of the home is replaced too
Given an armed ticket, `SCRATCH_BASE` rebound, `session_id` "other"
When a write is refused with
| HOME | file_path | recorded path |
| `<h>` | `/tmp/claude-1000/<dashed h>-GitHub-x/s1/scratchpad/f.py` | `/tmp/claude-1000/-~-GitHub-x/s1/scratchpad/f.py` |
| `<h>` | `/tmp/claude-1000/-tmp-claude-1000-<dashed h>-GitHub-x/f.py` | `/tmp/claude-1000/-tmp-claude-1000--~-GitHub-x/f.py` |
| `<tmp>/home/john.doe` | `/tmp/c/<dashed of it>-GitHub-x/f.py` | `/tmp/c/-~-GitHub-x/f.py` |
Then the recorded path is the row's, and the raw line contains no `zq7user` (rows 1-2) and no `john` (row 3).
Seam: as AC-01.

### AC-03: Only the whole home is replaced
Given an armed ticket
When a write is refused with
| HOME | file_path | recorded path |
| `/home/al` | `/home/alice/x.py` | `/home/alice/x.py` |
| `/home/al/` | `/home/al/x.py` | `~/x.py` |
| `/home/al` | `/HOME/AL/x.py` | `/HOME/AL/x.py` |
| `/home/al` | `/srv/home/al/x.py` | `/srv~/x.py` |
| `/home/al` | `/tmp/c/-home-alice-GitHub/f.py` | `/tmp/c/-home-alice-GitHub/f.py` |
| `/home/al` | `/tmp/c/-home-al/f.py` | `/tmp/c/-~/f.py` |
| `/h` | `/tmp/x-h-y/f.py` | `/tmp/x-h-y/f.py` |
| `/` | `/etc/hosts` | `/etc/hosts` |
| `/` | `/tmp/claude-1000/-x-y/f.py` | `/tmp/claude-1000/-x-y/f.py` |
| unset | `<passwd home>/x.py` | `~/x.py` |
| empty | `<passwd home>/x.py` | `~/x.py` |
| `/` | `<passwd home>/x.py` | `<passwd home>/x.py` |
| `al` | `/home/hal/x.py` | `/home/hal/x.py` |
| `al` | `/tmp/c/al-x/f.py` | `/tmp/c/al-x/f.py` |
Then the recorded path is the one in the row. (The passwd rows are skipped, with the reason, where the account's passwd
home is `/` or missing.)
Seam: as AC-01.

### AC-04: What the guard decides does not change
Given `HOME=<h>`, the repository at `<h>/GitHub/repo`, an armed ticket with `counters.amendments` = 1
When (a) an Edit of `<h>/notes.md`, (b) a Write of `/etc/hosts`, (c) a Write of `src/other/x.py` (out of scope) are refused
Then each exits 2 with exactly one new `scope_block` line: (a) stderr contains "'<h>/notes.md' resolves outside the
repository", reason `outside_repo`, tool `Edit`, `amendments_used` 1; (b) stderr contains "'/etc/hosts' resolves
outside", recorded `/etc/hosts`, reason `outside_repo`; (c) recorded `src/other/x.py`, reason `out_of_scope`.
Seam: as AC-01.

Proof routes: none recorded; G1 is N/A (`[runtime]` not configured).

## allowed_paths (approved)
- `template/.harness/bin/commands/hooks/guard.py`: the change (`block_detail`, a small helper)
- `tests/test_guard_home_ac*.py`, `tests/guard_home_support.py`: one test file per AC, shared helper (puts
  `template/.harness/bin` and `template/.harness/tests` on `sys.path`; `GuardCase`-style `SCRATCH_BASE` rebinding; `HOME`
  set, unset or empty per test through `mock.patch.dict(os.environ)`, `guard` imported before the patch; a repository
  root that can be placed under `<h>` for AC-04, apart from `RepoCase`'s own temp root)

## Scope sweep
- Tests that pin `block_detail` or `outside_repo`: `template/.harness/tests/test_guard.py:195` (reason of a project-memory
  write, `[1]` only) and `:259` (`<git commit>` rows): reason and Bash rows unchanged, no hit.
  `test_commit_scope.py:33` is `h commit`'s own refusal, not the guard: no hit.
- Other writers of home paths into committed files (reviewer notes in handoffs, `h review` packets): outside this
  issue; noted for #111's audit.
- S-01 (new public identifier): the helper `redact_home` in `guard.py`; `git grep redact_home`: no hit.
- The raw home path stays in the stderr message (the agent's), and agents sometimes paste it into handoffs: deferred to #111's history audit, on purpose.

## Dependency manifest
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| none | | | | proceed |

## Impact Analysis
- Touched: `guard.py` (`_home`, `redact_home`, `block_detail`'s outside-repo branch, `main`'s recording). What the guard allows or blocks is unchanged (AC-04).
- Riskiest point: the hook runs on every write; a crash there allows the write. Now guarded by the `try` in `main` and its test.
- Blast radius: every project that installs the next harness version; the running copy here moves by upgrade.

## Plan
- [x] RED e0cd7ca (AC-01..04; AC-04 and the root-home test green by design, preservation).
- [x] GREEN b786279 (`redact_home`, one attempt).
- [x] G2 corrections: df12b3d (two AC-02 rows, tdd-reviewer), 81aad73 (fail-closed recording, security-reviewer).

## Progress
- 2026-12-15: loaded; draft; tdd-reviewer plan NEEDS_REVISION twice, then READY; approved (pause 708f29aa85c6, A/A); FU-4 moved to #150.
- RED e0cd7ca (READY); GREEN b786279; G2: tdd-reviewer READY, security-reviewer CHANGES_REQUIRED (the handoff held the home path; fail-open hardening) then PASS after df12b3d and 81aad73.
- Gates at 81aad73: G0 0, G0-scope 0, G0b GREEN (679 tests OK, 34 skipped; selftest 471 OK), G1 N/A (not configured), G2 `h gate full` GREEN.
- Follow-ups FU-1..3 commented on #111 (pause b1399e8f2103).

## Current state
PR #151 open; reviewed 81aad73, head 7cb34f7 (F-01 fixed); CI green. Merge pause: see the latest human_pause of WF-124. G1: N/A (not configured).

## Next steps
The PR and its cross-family review; the human merges.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | G2 security P3: other spellings of the home recorded raw | comment_on #111 | #111 |
| FU-2 | G2 security P3: HOME differing from the passwd home | comment_on #111 | #111 |
| FU-3 | G2 security note: WF-101's handoff holds the username | comment_on #111 | #111 |
| FU-4 | issue comment (scratchpad layout) | new_ticket (owner, pause 708f29aa85c6) | #150 |

## Agent Outputs

### 2026-12-15T13:47:50+00:00 — tdd-reviewer <!-- agent-json:44bd63319e -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "'nor the username' is not a concrete value. With HOME set to a temp dir, the 'username' is its last path part. A short name such as 'al' is a substring of field names in the line ('allowed' is not one today, but the check is fragile), and the AC does not define it. Pin it as a distinctive basename (for example <tmp>/home/zq7user) and assert that the raw line contains neither '<h>' nor 'zq7user'.",
        "The only committed channel is right: _emit_block (guard.py:262-283) is the only writer of the path, and the other fields are safe (checkout = cfg.root.name and session_id, signals.py:127-136). Retro groups by detail.path (retro.py:123) and state._resolve_matching_block matches globs on it (state.py:291-303). Both only read what was recorded. They need no row of their own, but the AC should say the signal line is the single channel on purpose, and that stderr stays raw for the agent (see AC-04).",
        "Missing row for the realistic combined case: a path under the home that also holds the dashed home, for example '<h>/.claude/projects/<dashed h>-GitHub-x/memory/m.md'. It should give '~/.claude/projects/-~-GitHub-x/memory/m.md'. This pins that both rules apply to one path and that the project-memory refusal branch (guard.py:147) also records under outside_repo.",
        "Not stated: whether the rule runs on the raw text (block_detail records `raw`, guard.py:228) or on the resolved path. Say 'raw text, no resolve, no normalisation'. Otherwise an implementation that resolves the path changes what gets recorded, and a symlinked home (/home/al -> /data/al) behaves differently."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Then the single new scope_block line, read as raw text from work/signals/signals.jsonl, has detail.path equal to the row's recorded path and contains neither '<h>' nor 'zq7user'. <h> = <tmp>/home/zq7user. The rule applies to the raw file_path text. Add the row '<h>/.claude/projects/<dashed h>-GitHub-x/memory/m.md' -> '~/.claude/projects/-~-GitHub-x/memory/m.md'.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "The dashed form is defined as 'every / made -'. As far as I recall, Claude Code turns every non-alphanumeric character into '-', not only '/'. So HOME=/home/john.doe or /home/a_b gives '-home-john-doe', which this rule misses, and the username leaks. Check the encoding and define the dashed home to match it. Add a row with a '.' or '_' in the username.",
        "Scratchpad exemption: '/tmp/claude-1000/-home-<user>-GitHub-x/<session>/scratchpad/f.py' has exactly the exempt layout (guard.py:77-87). A test built on RepoCase (as the draft's allowed_paths say) keeps the real SCRATCH_BASE. On a uid-1000 machine, a payload whose session_id equals <session> would be allowed, not refused. Use GuardCase, which rebinds SCRATCH_BASE (test_guard.py:46-48), or state that the payload's session_id differs from <session>.",
        "'the line holds no <user>' has the same definition problem as in AC-01: use the concrete distinctive username."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Given HOME=<tmp>/home/zq7user and SCRATCH_BASE rebound (GuardCase), with the payload session_id 'other': a refused write to '/tmp/claude-1000/<dashed h>-GitHub-x/s1/scratchpad/f.py' records '/tmp/claude-1000/-~-GitHub-x/s1/scratchpad/f.py', and the raw line has no 'zq7user'. Add the row HOME=<tmp>/home/john.doe, path '/tmp/claude-1000/<encoded h>-GitHub-x/f.py' -> '-~-GitHub-x', using the encoding Claude Code really uses.",
      "testable": false
    },
    {
      "ac": "AC-03",
      "issues": [
        "The 'unset' row cannot tell the implementations apart. Path.home() and os.path.expanduser fall back to the passwd entry when HOME is unset. An implementation that uses them would map the real user's home to '~', and it still passes the row because '/home/al' is not that home. Use pwd.getpwuid(os.getuid()).pw_dir as the row's path. Also decide on purpose whether 'unset' means no replacement or the passwd home: the passwd fallback is stronger for the invariant (R-03 spirit, and the issue's privacy goal). The owner should choose; the AC must pin the choice.",
        "Missing row HOME='' (empty). The Terms cover it but no Examples row tests it.",
        "Missing row HOME='/' with a path that contains '-', for example '/tmp/claude-1000/-x-y/f.py' -> unchanged. A naive dashed rule with home '/' makes the dashed home '-' and would rewrite every dash. The '/etc/hosts' row only proves the prefix rule.",
        "Missing segment-boundary rows for the dashed rule. It must start a path segment (after '/') and end at '-', '/' or the end of the text. Rows: HOME=/h, '/tmp/x-h-y/f.py' -> unchanged (starts mid-segment); HOME=/home/al, '/tmp/c/-home-al/f.py' -> '/tmp/c/-~/f.py' (dashed home ends the segment).",
        "Missing row for a home occurrence that is not a prefix, such as a relative path that climbs out ('../../..<h>/x.py'; rel_path accepts relative input, guard.py:68-70) or '/srv<h>/x'. The AC must state whether only a leading home is replaced (then the line can still hold <h>, which contradicts AC-01's 'contains neither <h>') or every boundary-delimited occurrence.",
        "Case is not stated. Add a row HOME=/home/al, '/HOME/AL/x.py' -> unchanged (comparison is case-sensitive), or state the rule.",
        "A path given with '~' already never reaches this rule: rel_path makes '~/x' repo-relative (<repo>/~/x), so it is not outside_repo. No row needed, but note it so nobody adds a wrong one."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Extend the Examples table with: HOME '' | '/home/al/x.py' | unchanged; HOME '/' | '/tmp/claude-1000/-x-y/f.py' | unchanged; HOME '/h' | '/tmp/x-h-y/f.py' | unchanged; HOME '/home/al' | '/tmp/c/-home-al/f.py' | '/tmp/c/-~/f.py'; HOME '/home/al' | '/HOME/AL/x.py' | unchanged; HOME unset | <passwd home>/x.py | <owner's choice, pinned>; a relative-climb row with its decided result.",
      "testable": false
    },
    {
      "ac": "AC-04",
      "issues": [
        "'the same message as before' has no concrete value. Pin it: stderr contains \"'<h>/notes.md' resolves outside the repository\" (the raw, unredacted path, because the message goes to the agent only). For /etc/hosts it contains \"'/etc/hosts' resolves outside\".",
        "'the same tool and amendments_used' needs values. Use a state with counters.amendments = 1 and assert tool == 'Edit' and amendments_used == 1.",
        "'the counts a retro reads' (issue text) is not asserted. Add: exactly one new scope_block line per refusal, reason 'outside_repo'.",
        "The inside-repo row should put the repo root under <h> (the real layout, for example <home>/GitHub/workflow). Then the row proves that a repo-relative path such as 'src/other/x.py' is recorded unchanged and not prefixed or rewritten. With the temp repo outside <h>, the row proves nothing about the new rule.",
        "Note, not blocking: the raw home path stays in the stderr message, and agents sometimes paste refusal messages into handoffs, which are committed. The sweep already defers 'other writers' to #111. Keep that deferral explicit."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Given HOME=<h>, a repo root at <h>/GitHub/repo, and counters.amendments=1: (a) an Edit of <h>/notes.md exits 2, stderr contains \"'<h>/notes.md' resolves outside the repository\", one new scope_block line has reason 'outside_repo', tool 'Edit', amendments_used 1; (b) /etc/hosts records '/etc/hosts' with reason 'outside_repo'; (c) a Write to 'src/other/x.py' (out of scope) records 'src/other/x.py' with reason 'out_of_scope'.",
      "testable": false
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "No AC pins that HOME is read at call time from os.environ. An import-time constant or Path.home() passes the set-HOME rows and fails or silently differs on the unset row. This is covered only if the AC-03 unset row uses the passwd home (see AC-03).",
      "suggested_name": "test_guard_home_ac03_unset_home_uses_pinned_rule",
      "target": "template/.harness/bin/commands/hooks/guard.py::block_detail (HOME read)"
    },
    {
      "blocking": true,
      "missing": "Boundary and degenerate-home rows (HOME='/', HOME='/h', mid-segment dashed text, non-'/' characters in the username) that would catch a dashed rule that rewrites text that is not the home.",
      "suggested_name": "test_guard_home_ac03_dashed_rule_leaves_non_home_text",
      "target": "template/.harness/bin/commands/hooks/guard.py::block_detail (dashed rule)"
    },
    {
      "blocking": false,
      "missing": "The S-01 line says 'grep at plan time' with no result recorded. .harness/checklists/scope-sweep.md has no item ids, so it is not a missing sweep id. Still, name the helper and record 'hit -> file' or 'no hit' before approval.",
      "suggested_name": null,
      "target": "work/handoffs/harness/WF-124-guard-home-path.md (Scope sweep)"
    }
  ],
  "infrastructure": [
    {
      "notes": "template/.harness/tests/test_guard.py:41-48 GuardCase and :270-273 Main.run_main. The draft names RepoCase (template/.harness/tests/support.py:51). Use GuardCase's SCRATCH_BASE rebinding, or copy it into tests/guard_home_support.py, or AC-02 can be exempted as an own scratchpad.",
      "requirement": "Guard test base that rebinds SCRATCH_BASE and runs guard.main with stdin and cwd",
      "status": "EXISTS"
    },
    {
      "notes": "RepoCase does not touch the environment. GitRepoCase (support.py:130-132) shows the save and restore pattern. Put an equivalent in tests/guard_home_support.py; unittest.mock.patch.dict on os.environ is fine (the environment is an external boundary).",
      "requirement": "HOME set, unset and empty per test, with restore",
      "status": "INCOMPLETE"
    },
    {
      "notes": "[ac] run (.harness/config.toml:33) sets PYTHONPATH=$PWD/../bin, which from tests/ is <repo>/bin and does not exist. tests/guard_home_support.py must itself insert template/.harness/bin and template/.harness/tests, as the existing tests/*_support.py files do. Keep one AC's tags per file.",
      "requirement": "sys.path for tests/ at the repo root",
      "status": "INCOMPLETE"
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

### 2026-12-15T13:50:46+00:00 — tdd-reviewer <!-- agent-json:c86b8e7b28 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "Earlier findings are resolved: zq7user is a concrete username, the rule runs on the raw text, the combined row is there, the signal line is named as the only committed channel, and stderr stays raw. I worked every row by hand against Terms rule 1 then rule 2, and each recorded path follows. In row 5, rule 1 gives '~/.claude/projects/<dashed h>-GitHub-x/…'. Rule 2 then matches the dashed home, which has '/' before it and '-' after it, and gives '~/.claude/projects/-~-GitHub-x/memory/m.md'. Row 4: rel_path(<h>) is None, so the write is refused as outside_repo and recorded as '~'.",
        "'<temp dir>' is not tied down. RepoCase puts the repository at its own mkdtemp (template/.harness/tests/support.py:57). If <h> is built as self.root/home/zq7user, every row is inside the repository. It is then refused as out_of_scope and recorded as 'home/zq7user/…', which contains zq7user, so GREEN can never pass. State that <temp dir> is a separate mkdtemp, outside the repository root.",
        "Row 5 goes through the project-memory branch (guard.py:147). block_detail still records outside_repo (guard.py:226-228), but the Then-step does not assert the reason. Add `reason outside_repo` to the Then-step so the row pins what the first round asked for (not blocking)."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Given HOME=<h>, where <h> = <T>/home/zq7user and <T> is a temp dir created apart from the repository root … Then detail.path is the row's recorded path, detail.reason is 'outside_repo', and the raw line contains neither <h> nor 'zq7user'.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "Earlier findings are resolved: the dashed home now turns every non-alphanumeric character into '-', the john.doe row is there, SCRATCH_BASE is rebound and session_id is 'other'. Row 1: rule 1 finds no <h> in the path; rule 2 finds the dashed home after '/' and before '-', giving '/tmp/claude-1000/-~-GitHub-x/s1/scratchpad/f.py'. Row 2: '-tmp-claude-1000-' followed by the dashed home is '-tmp-claude-1000--tmp-…-zq7user-GitHub-x'. The dashed home has '-' before and after it, so it becomes '-tmp-claude-1000--~-GitHub-x'. Row 3: '-<T dashed>-home-john-doe' after '/' and before '-' gives '/tmp/c/-~-GitHub-x/f.py'. All three rows are correct."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Rows checked by hand, and each follows from the rule. 'alice': rule 1 fails because 'i' follows the home, and '-home-al' is absent. The trailing-'/' row is stripped and gives '~/x.py'. The case-sensitive row is unchanged. '/srv/home/al/x.py' gives '/srv~/x.py': a home starts with '/', so rule 1 always starts on a path-segment boundary, and this is deliberate over-redaction. '-home-alice-GitHub': the next character 'i' fails the boundary. '/tmp/c/-home-al/f.py' gives '/tmp/c/-~/f.py'. With HOME '/h', the '-h' in 'x-h-y' has 'x' before it, so it fails the left boundary. The HOME '/' rows are unchanged. Unset and empty with the passwd home give '~/x.py'.",
        "Option A is pinned by the unset and empty rows. The empty row also tells it apart from os.path.expanduser: with HOME='', expanduser('~') returns '/', which would leave the path unchanged.",
        "The Terms say 'a home of / means no home', but no row tells that apart from falling back to the passwd home. Stripping the trailing '/' turns '/' into '', which an implementation could treat as 'empty → passwd'. Both HOME '/' rows ('/etc/hosts' and '/tmp/claude-1000/-x-y/f.py') come out unchanged under either reading. Add the row HOME '/' | '<passwd home>/x.py' | '<passwd home>/x.py' (unchanged), or change the Terms if the owner wants the fallback there. Also state the order: '/' and any HOME made only of '/' are checked before the strip.",
        "A relative HOME (not starting with '/') mangles text that is not the home. Rule 1 has no left boundary of its own; it relies on the home starting with '/'. With HOME='al', '/home/hal/x.py' becomes '/home/h~/x.py', and '/tmp/normal' becomes '/tmp/norm~'. Rule 2 rewrites any 'al' that starts a segment. State that a HOME that is not absolute counts as unset (passwd) or as no home, and add a row such as HOME 'al' | '/home/hal/x.py' | unchanged.",
        "Test environment: the unset and empty rows depend on pw_dir. If the account's passwd home is '/' or does not exist (some CI containers), the row cannot hold. Say what the test does then (for example, skip with a reason)."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Add the rows: HOME '/' | '<passwd home>/x.py' | unchanged; HOME 'al' | '/home/hal/x.py' | unchanged. Add to the Terms: 'A HOME that is not absolute, or is made only of /, means no home (checked before the trailing / is stripped).'",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "The values are now concrete and match the code. (a) The message is f\"{raw!r} resolves outside the repository\" (guard.py:155). block_detail gives outside_repo, the tool comes from the payload and amendments_used from counters (guard.py:278). (b) '/etc/hosts' is recorded as is. (c) rel_path gives 'src/other/x.py', recorded as out_of_scope (guard.py:229-230), as long as the armed allowed_paths do not cover src/other/** (GuardCase.arm uses src/app/**).",
        "Infrastructure: putting the repository at <h>/GitHub/repo needs a test base whose root is not RepoCase's mkdtemp. RepoCase hard-codes self.root (support.py:57). The shared helper in tests/guard_home_support.py must build the repository under <h>. Name it in allowed_paths notes or in the plan."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "The committed handoff quotes real folder names from this machine. They carry a person's full name ('<first> <last>' and its dashed form) and a private project name ('<project-b>'). This ticket exists to stop committing usernames before the repository goes public (#111), and AGENTS.md forbids committing what private/ describes. Replace them with made-up examples (for example '/home/jo doe' → '-home-jo-doe', 'a_b' → 'a-b').",
      "suggested_name": null,
      "target": "work/handoffs/harness/WF-124-guard-home-path.md:24-27 (Terms, evidence for the dashed form)"
    },
    {
      "blocking": true,
      "missing": "The evidence for Claude Code's folder naming ('seen on this machine', the names under ~/.claude/projects) is not a path in the checkout. There is no evidence/WF-124/ folder. Record a redacted listing, with the usernames and project names replaced, at for example work/handoffs/harness/evidence/WF-124/claude-folder-naming.txt, and cite it.",
      "suggested_name": null,
      "target": "work/handoffs/harness/evidence/WF-124/"
    },
    {
      "blocking": true,
      "missing": "No row tells 'HOME=/ means no home' apart from 'HOME=/ falls back to the passwd home'.",
      "suggested_name": "test_guard_home_ac03_root_home_does_not_fall_back_to_passwd",
      "target": "template/.harness/bin/commands/hooks/guard.py::block_detail (home of '/' vs passwd fallback)"
    },
    {
      "blocking": true,
      "missing": "A HOME that is not absolute lets rule 1 and rule 2 rewrite text in the middle of a path segment that is not the home. Neither the Terms nor a row covers it.",
      "suggested_name": "test_guard_home_ac03_relative_home_changes_nothing",
      "target": "template/.harness/bin/commands/hooks/guard.py::block_detail (relative HOME)"
    }
  ],
  "infrastructure": [
    {
      "notes": "template/.harness/tests/test_guard.py:41-48 (GuardCase). Copy the rebinding into tests/guard_home_support.py.",
      "requirement": "Guard test base that rebinds SCRATCH_BASE and runs guard.main with stdin and cwd",
      "status": "EXISTS"
    },
    {
      "notes": "RepoCase fixes self.root = mkdtemp (template/.harness/tests/support.py:57). tests/guard_home_support.py needs a variant that takes the root path. The <T> for <h> must be a separate mkdtemp.",
      "requirement": "A home temp dir apart from the repository root, and for AC-04 a repository built under <h>/GitHub/repo",
      "status": "INCOMPLETE"
    },
    {
      "notes": "mock.patch.dict(os.environ) as planned. Import guard before the patch so that an import-time read of HOME fails the rows.",
      "requirement": "HOME set, unset or empty per test, with restore; passwd home read through pwd",
      "status": "INCOMPLETE"
    },
    {
      "notes": "[ac] run (.harness/config.toml:33) sets PYTHONPATH=$PWD/../bin, which does not exist from tests/. guard_home_support.py must insert template/.harness/bin and template/.harness/tests itself. One AC's tags per file, as planned.",
      "requirement": "sys.path for tests/ at the repository root",
      "status": "INCOMPLETE"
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

### 2026-12-15T13:51:49+00:00 — tdd-reviewer <!-- agent-json:20b8f2c1c0 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "Round-two findings are resolved. <T> is now a temp folder apart from the repository root, so <h> cannot fall inside the repo and get recorded as out_of_scope. The Then-step asserts detail.reason outside_repo, which pins the project-memory branch on row 5. I re-checked all five rows against rule 1 and then rule 2, and each recorded path follows."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "Unchanged since round two and still correct.",
        "Not blocking: the evidence directly shows that '/', ' ' and '_' become '-'. Row 3 depends on '.' becoming '-' ('/home/john.doe' -> '-home-john-doe'), and the listing has no example of that. The Terms rule ('every character that is not an ASCII letter or digit') extends the evidence to cover it. If a real '.'-bearing folder name can be shown in redacted form, add one line to the evidence file. Also, the placeholder '<project-b>' on line 7 still contains an underscore, so the '_' -> '-' claim rests on the prose in line 2, not on the listing itself."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Round-two findings are resolved. The Terms now say that a HOME that is not absolute, or is made only of '/', means no home and gets no passwd fallback, and that this is checked before the trailing '/' is stripped.",
        "Each new row follows from the rule. HOME '/' with '<passwd home>/x.py' is unchanged: no home and no fallback, so this row separates 'no home' from 'empty after strip -> passwd'. HOME 'al' with '/home/hal/x.py' is unchanged, because the home is not absolute; a naive rule 1 would give '/home/h~/x.py'. HOME 'al' with '/tmp/c/al-x/f.py' is unchanged; a naive rule 2 would give '/tmp/c/-~-x/f.py'.",
        "The skip rule for the passwd rows (account's home is '/' or missing) is stated and gives a reason. Existing rows are unchanged and still follow from the rule."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "Round-two infrastructure note resolved. allowed_paths now names a repository root that can be placed under <h>, apart from RepoCase's own temp root."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Privacy check: no real username, personal name or home path remains. I searched both files for the account name, the owner's name, '/home/<lowercase>' and 'Users/<Name>'. Every hit is a made-up example (jo doe, john.doe, al, alice, hal, zq7user) or a placeholder. Not blocking: the unredacted suffix '-pstack' on '<project-c>-pstack' (line 5) may be part of a private project or worktree name. The owner should confirm it reveals nothing that private/ describes, or replace it with '<suffix>'.",
      "suggested_name": null,
      "target": "work/handoffs/harness/evidence/WF-124/claude-folder-naming.txt:5"
    }
  ],
  "infrastructure": [
    {
      "notes": "template/.harness/tests/test_guard.py:41-48 (GuardCase); copy the rebinding into tests/guard_home_support.py.",
      "requirement": "Guard test base that rebinds SCRATCH_BASE and runs guard.main with stdin",
      "status": "EXISTS"
    },
    {
      "notes": "Planned in allowed_paths (tests/guard_home_support.py); RepoCase hard-codes its root (template/.harness/tests/support.py:57).",
      "requirement": "Home temp folder <T> apart from the repo root; for AC-04, a repo built under <h>/GitHub/repo",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned: mock.patch.dict(os.environ), with guard imported before the patch.",
      "requirement": "HOME set, unset, empty or relative per test, with restore; passwd home through pwd, with a skip when it is '/' or missing",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned: guard_home_support.py inserts template/.harness/bin and template/.harness/tests itself. Keep one AC's tags per file.",
      "requirement": "sys.path for tests/ at the repository root",
      "status": "INCOMPLETE"
    }
  ],
  "mode": "plan",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-15T13:58:11+00:00 — tdd-reviewer <!-- agent-json:dd0466f155 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Not a defect, a note: the new line is picked out with the substring test '\"scope_block\"' in line, not by parsing the JSON and checking type == 'scope_block'. No path in these rows contains that text, and the assertEqual(len(new), 1) on line 106 catches any miscount. A parsed check would still be sturdier.",
      "suggested_name": null,
      "target": "tests/guard_home_support.py:105"
    },
    {
      "blocking": false,
      "missing": "Not a defect, a note: the skip covers a missing passwd entry (KeyError) and an empty or '/' pw_dir. It does not cover a pw_dir that does not exist on disk, such as '/nonexistent' in containers. Under the rule as written that is correct, because the rule works on the text and never checks the disk. It only matters if GREEN adds a check that the folder exists. Do not add one.",
      "suggested_name": null,
      "target": "tests/guard_home_support.py:40-45 (passwd_home)"
    },
    {
      "blocking": false,
      "missing": "Not a defect, a note: a path inside the repository never contains the home, so row (c) stays green even if GREEN redacts every reason, not only outside_repo. Rows (a) and (b) are the parts that react to a change: (a) fails if the stderr message gets redacted, and (a) and (c) fail if the reason, tool, amendments_used or exit code change. This was accepted at the plan gate.",
      "suggested_name": null,
      "target": "tests/test_guard_home_ac04.py:25-27 (row c)"
    },
    {
      "blocking": false,
      "missing": "Not a defect, a note: the AC-04 test and the AC-03 test test_a_root_home_does_not_fall_back both pass today. This is acceptable. AC-04 is a preservation AC: no correct implementation can make it fail before the change, so it should be recorded as a characterization test that is green before and after on purpose, not forced to RED. Its value shows at GREEN and at final: it must stay green, and its stderr assertion fails if the message gets redacted. The root-home test guards against falling back to the passwd home, and the AC-03 file is red overall. Record in the handoff's Progress that both are green on purpose, so G0 and the final review do not read them as vacuous.",
      "suggested_name": null,
      "target": "tests/test_guard_home_ac04.py, tests/test_guard_home_ac03.py:38-44"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/guard_home_support.py:54-63. <T> and the repository each get their own mkdtemp. repo_under_home builds the repository at <h>/GitHub/repo, and checkout = root.name = 'repo', which does not leak zq7user.",
      "requirement": "Home temp folder <T> apart from the repository root; for AC-04, a repository under <h>/GitHub/repo",
      "status": "EXISTS"
    },
    {
      "notes": "tests/guard_home_support.py:97-104. env is a copy of os.environ with HOME removed or set. mock.patch.dict(clear=True) applies it only around guard.main (the decision and _emit_block both run inside) and restores the whole environment afterwards. guard is imported at line 27, before any patch, so an implementation that reads HOME at import time fails the rows.",
      "requirement": "HOME set, unset or empty only while guard.main runs, then restored",
      "status": "EXISTS"
    },
    {
      "notes": "tests/guard_home_support.py:69-73. The rebinding uses guard's module global, which in_own_scratchpad reads when it runs (guard.py:79,84), and is restored by addCleanup. Even against the real /tmp/claude-1000, AC-02 row 1 has parts[1]='s1', not 'other', so no row can be allowed instead of refused. The other paths do not sit under the base.",
      "requirement": "SCRATCH_BASE rebinding",
      "status": "EXISTS"
    },
    {
      "notes": "tests/guard_home_support.py:84-85,105-107. The signal file is read as raw text with Path.read_text, not through the signals API. signals.emit writes json.dumps(ensure_ascii=False) (signals.py:138), which does not escape '/', so assertNotIn(h, raw) and assertNotIn('zq7user', raw) check the committed bytes.",
      "requirement": "Outside observation of the committed channel",
      "status": "EXISTS"
    },
    {
      "notes": "tests/guard_home_support.py:20-25 adds template/.harness/bin and template/.harness/tests to sys.path. Each test_guard_home_acNN.py carries only its own AC's tag.",
      "requirement": "sys.path for tests/ at the repository root; one file per AC",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "notes_rows_worked": "I worked every row by hand against Terms rule 1 and then rule 2, with <T> = mkdtemp('home-').resolve() and <h> = <T>/home/zq7user. AC-01: rows 1-4 come out by rule 1. Row 5 becomes '~/.claude/projects/<d>-GitHub-x/…' after rule 1, then rule 2 sees '/' before and '-' after the dashed home and gives '/-~-GitHub-x'. Expected values are correct, and the reason is outside_repo because block_detail ignores the project-memory branch (guard.py:226-228). AC-02 row 1: <h> does not appear in the path, and the dashed home sits between '/' and '-', so the result is '/tmp/claude-1000/-~-GitHub-x/…'. Row 2: the dashed home starts with '-' and comes right after '-tmp-claude-1000-', so the boundary character before it is '-' and the result is '-tmp-claude-1000--~-GitHub-x'. Row 3: dashed(<T>/home/john.doe) sits between '/' and '-', giving '/tmp/c/-~-GitHub-x/f.py'. All three are correct. The '_' that mkdtemp can put in <T> becomes '-' under the same definition, so the expected values change from run to run but always follow the rule, and only an implementation that gets the dashed form wrong would fail. AC-03: all 11 rows and the 3 passwd cases match the rule (alice, /srv~, mid-segment '-h', root and relative HOME). The paths sit outside the repository mkdtemp, so every one of them is refused as outside_repo. Files: tests/guard_home_support.py, tests/test_guard_home_ac01.py, tests/test_guard_home_ac02.py, tests/test_guard_home_ac03.py, tests/test_guard_home_ac04.py",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-15T14:00:01+00:00 — tdd-reviewer <!-- agent-json:666e4f5d5e -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_guard_home_ac02.py::DashedHome::test_the_dashed_home_is_replaced, tests/test_guard_home_ac01.py and tests/test_guard_home_ac03.py all stay green without '^|' at guard.py:243. No row puts the dashed home at the start of the text. The case can happen: a relative file_path such as '-home-al/../../../x' that climbs out of the repo is refused as outside_repo, and the Terms (rule 2, 'preceded by the start of the text') redact it. Not blocking: the path is rare and the code matches the rule.",
      "suggested_name": "test_a_relative_path_starting_with_the_dashed_home_is_redacted",
      "target": "template/.harness/bin/commands/hooks/guard.py:243 (rule 2, the '^' alternative of the left boundary)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no tagged test stays red without '|$' in '(?=[-/]|$)' at guard.py:243. No row ends the text with the dashed home (for example '/tmp/c/<dashed h>'). The '/' and '-' alternatives are pinned by AC-03 '/tmp/c/-home-al/f.py' and AC-02 rows 1-2. Not blocking.",
      "suggested_name": "test_a_path_ending_in_the_dashed_home_is_redacted",
      "target": "template/.harness/bin/commands/hooks/guard.py:243 (rule 2, the '$' alternative of the right boundary)"
    },
    {
      "blocking": false,
      "missing": "Accepted at the plan and RED gates, noted again here: if redact_home were also applied to the in-repo path at :259, every tagged test would stay green. The AC-04 row (c) path 'src/other/x.py' contains no home. This does not change the outcome under the rule, because a repo-relative path cannot contain an absolute home. Not blocking.",
      "suggested_name": null,
      "target": "template/.harness/bin/commands/hooks/guard.py:257 (redaction applied only on the outside_repo branch)"
    },
    {
      "blocking": false,
      "missing": "Untested: no test removes the passwd entry or the pwd module. Deleting the except clause would raise only on platforms or accounts without a passwd entry, and the AC-03 passwd tests skip there (tests/test_guard_home_ac03.py:32-33,41-42). Covering it would need a mock of pwd.getpwuid, which is an OS boundary, so a mock is acceptable. Not blocking.",
      "suggested_name": "test_unset_home_without_a_passwd_entry_records_the_raw_path",
      "target": "template/.harness/bin/commands/hooks/guard.py:226-227 (the ImportError/KeyError/AttributeError handling of the passwd fallback)"
    }
  ],
  "deletion_analysis": {
    "not_absolute_and_root_only_check (guard.py:228)": "Sensitive. Deleting 'not home.startswith(\"/\")' turns '/home/hal/x.py' into '/home/h~/x.py' under HOME 'al' (ac03 :17). Deleting 'not home.strip(\"/\")' leaves the home empty after the strip, and rule 1 then rewrites '/etc/hosts' to '~/etc~/hosts' (ac03 :15-16). Moving the check after the strip and treating '' as unset fails test_a_root_home_does_not_fall_back (:38-44). The check runs before the strip, as the Terms say.",
    "passwd_fallback (guard.py:221-227)": "Sensitive. Deleting it fails test_unset_or_empty_home_falls_back_to_the_system_home for both unset and empty (test_guard_home_ac03.py:29-36). The 'or \"\"' that treats empty as unset is pinned by the empty subtest, which also rules out os.path.expanduser. The test skips only where the passwd home is '/' or missing.",
    "read_at_call_time": "Pinned. guard is imported at tests/guard_home_support.py:27, before HOME is patched per call (:103), so an import-time constant fails the rows. Path.home() or expanduser fail the empty-HOME subtest.",
    "redact_call_in_block_detail (guard.py:257)": "Sensitive. Deleting the call fails every AC-01 and AC-02 row. Redacting the stderr message as well fails AC-04 (a), which asserts \"'<h>/notes.md' resolves outside the repository\" (test_guard_home_ac04.py:16). A change to the reason, tool, amendments_used or exit code fails AC-04 (:15-18, 20-27).",
    "rule_1 (guard.py:241)": "Sensitive. Deleting it fails AC-01 rows 1-4 (tests/test_guard_home_ac01.py:13-16; detail.path and assertNotIn(h, raw)). Dropping the '(?=/|$)' boundary fails AC-03 '/home/alice/x.py' (test_guard_home_ac03.py:8). Dropping '$' fails AC-01 row 4 (Write <h> -> '~'). Adding IGNORECASE fails AC-03 '/HOME/AL/x.py' (:10). There is no left boundary, as the rule says ('/srv~/x.py', :11, pins it).",
    "rule_2 (guard.py:242-243)": "Sensitive. Deleting it fails all three AC-02 rows and AC-01 row 5. Narrowing the dashing to '/' only fails the john.doe row (test_guard_home_ac02.py:19-20). Dropping the left boundary fails AC-03 '/tmp/x-h-y/f.py' (:14) and 'al-x' (:18). Dropping '-' from the lookbehind fails AC-02 row 2, and dropping '/' fails AC-02 row 1. Dropping the right boundary fails AC-03 '-home-alice-GitHub' (:12). Replacing with '~' instead of '-~' fails AC-02 and AC-01 row 5. Insensitive: the '^' and '$' alternatives (see coverage_gaps).",
    "trailing_slash_strip (guard.py:230)": "Sensitive. Without rstrip, HOME '/home/al/' does not match '/home/al/x.py' (expected '~/x.py', ac03 :9). For HOME '/', the strip is reached only after the root check, so it never yields ''."
  },
  "infrastructure": [
    {
      "notes": "tests/test_guard_home_ac01.py:10, ac02.py:11, ac03.py:24,30,39, ac04.py:12. Each file carries only its own AC.",
      "requirement": "AC tags in the configured format '@ac(WF-124:AC-NN)' (.harness/config.toml:31), one AC per file",
      "status": "EXISTS"
    },
    {
      "notes": "Tested through its public seam guard.main -> block_detail -> redact_home by all four AC files. There is no direct unit test, and the ACs do not need one.",
      "requirement": "New public function redact_home has a test",
      "status": "EXISTS"
    },
    {
      "notes": "AGENTS.md and [gates] full (.harness/config.toml:40) declare no coverage floor. The change only adds tests.",
      "requirement": "Coverage floor not lowered",
      "status": "EXISTS"
    },
    {
      "notes": "tests/ at the repo root, inside allowed_paths. The shared helper tests/guard_home_support.py:20-25 puts template/.harness/bin and template/.harness/tests on sys.path.",
      "requirement": "Test placement",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "rule_conformance": "The code matches Terms exactly. Home: HOME, or pw_dir when HOME is unset or empty. It is None when not absolute or made only of '/', checked before the strip, with no fallback. It is read per call. Rule 1 replaces every occurrence followed by '/' or the end of the text with '~'. Rule 2 runs after rule 1 on the text from rule 1: every non-[A-Za-z0-9] character of the home becomes '-', and each occurrence preceded by start, '/' or '-' and followed by '-', '/' or end becomes '-~'. Both rules are case-sensitive and work on the raw file_path, with no resolve. Two small notes, neither a defect. The root and absolute check also applies to the passwd home (a pw_dir of '/' gives no home), which agrees with the Terms' 'no home'. The order of the two rules does not change any row's result, because neither replacement can create or destroy a match for the other.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-15T14:00:23+00:00 — security-reviewer <!-- agent-json:45792a4c1b -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "the user's home path and OS username",
      "dimension": "data-protection",
      "evidence": "This ticket's own handoff is still untracked and will be committed at close. It contains the real absolute home path, with the OS username, in two places: line 413 (the tdd-reviewer 'infrastructure' note '/home/<user>/GitHub/workflow/template/.harness/tests/test_guard.py:41-48') and line 501 ('notes_rows_worked', which lists five '/home/<user>/GitHub/workflow/tests/...' paths). These came from pasting the reviewer agents' JSON, which uses absolute paths. The issue exists to stop exactly this leak before the repository goes public. The scope sweep (line 106) puts 'reviewer notes in handoffs' in #111 as a general follow-up, but these two lines are new and come from this ticket.",
      "location": "work/handoffs/harness/WF-124-guard-home-path.md:413",
      "owasp": "A02:2021-Cryptographic Failures (sensitive data exposure)",
      "remediation": "Before the close commit, rewrite these paths as repo-relative ones (tests/guard_home_support.py, template/.harness/tests/test_guard.py:41-48) or as '~/...'. Then re-grep the handoff and evidence/WF-124/ for the home and the username. Do this also for the agent outputs added later at G2, including this one.",
      "severity": "P2"
    },
    {
      "data_at_risk": "OS username (and Windows profile name on WSL) in detail.path",
      "dimension": "data-protection",
      "evidence": "redact_home works on the raw text. That is the approved Terms rule: no resolve, no normalisation, case-sensitive. The guard's decision, however, uses Path.resolve() (rel_path, guard.py:72). So any other spelling of the same location is still recorded with the username: '/home/al/../al/x' becomes '~/../al/x'; '/home//al/x' and '/home/./al/x' pass through unchanged; so do a symlinked or aliased home (for example /var/home/al -> /home/al) and a different case on a case-insensitive file system ('/Users/Al'). On WSL (this platform), a Windows profile path '/mnt/c/Users/<name>/...' is not the home and is recorded as is. Agents rarely write such paths, so the risk is low, and the owner approved the rule.",
      "location": "template/.harness/bin/commands/hooks/guard.py:241",
      "owasp": "A02:2021-Cryptographic Failures (sensitive data exposure)",
      "remediation": "Optional follow-up for #111: also redact the os.path.normpath of the raw path and the resolved path against the home and its realpath. Or record only a coarse class for outside_repo paths (for example '~/…' or '/tmp/…') instead of the full path.",
      "severity": "P3"
    },
    {
      "data_at_risk": "the passwd home path and username",
      "dimension": "data-protection",
      "evidence": "The passwd home is used only when HOME is unset or empty. If HOME is set to something else (a sandbox, a CI runner, a sudo or container wrapper) while the account's real home is still on disk, a refused write under the real passwd home is recorded raw. This follows the owner's decision ('HOME unset/empty falls back'), so it is a residual risk, not a defect.",
      "location": "template/.harness/bin/commands/hooks/guard.py:220",
      "owasp": "A02:2021-Cryptographic Failures (sensitive data exposure)",
      "remediation": "Optional: when HOME is set, absolute and different from pw_dir, apply both rules to the passwd home as well.",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "auth",
      "evidence": "block_detail, and now redact_home inside it, runs outside the best-effort try of _emit_block. If it raised, main would die with exit 1 after printing the block message. Claude Code treats exit 1 as a non-blocking error, so the write would be allowed (fail open). I found no input that reaches this today. HOME is always a str: re.escape and the fixed patterns cannot raise, and pwd errors (KeyError, ImportError, AttributeError) are caught. A non-str file_path would already make decide/rel_path crash before this point, which is pre-existing behaviour. This is hardening only: the change does not weaken the decision, because decide's code is computed first and returned unchanged (guard.py:358-364).",
      "location": "template/.harness/bin/commands/hooks/guard.py:362",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Defense in depth: compute block_detail inside the try in _emit_block, or wrap lines 362-363 in try/except Exception, so telemetry can never change the exit code 2. Optionally add OSError to the except at guard.py:226.",
      "severity": "P3"
    }
  ],
  "notes": [
    "Scanner: none is configured (evidence/WF-124/gate-security.txt: '[gates] security is not configured ... no scanner configured'), so there is nothing to triage.",
    "Regex injection and ReDoS: none. HOME is passed through re.escape in both patterns (guard.py:241, 243). The dashed form contains only [A-Za-z0-9-]. The lookbehind is fixed-width, and there is no nested quantifier, so matching is linear.",
    "Odd HOME values: a relative HOME, '/' or '//' gives None and no replacement (guard.py:228). A trailing '/' is stripped. Non-UTF-8 bytes in HOME (surrogate-escaped) are handled by re. Any encode error at write time happens inside _emit_block's try and is swallowed, which is safe for the decision.",
    "Other detail fields (reason, tool, agent_id, agent_type, amendments_used, phase, session_id, checkout = repo folder name) carry no home. In-repo paths are recorded repo-relative, so a repo under the home does not leak it (AC-04 row c). The stderr message stays raw by design (AC-04 asserts this).",
    "JSON escaping: redaction runs before serialisation. signals.emit uses json.dumps(ensure_ascii=False), which does not escape '/', so the raw-text assertions in the tests check the committed bytes. A percent-encoded form cannot occur: file_path is a file-system path, not a URL.",
    "Invariant tests: tests/test_guard_home_ac01..04.py cover the invariant, the dashed form, the boundaries (alice, /srv, mid-segment '-h', root and relative HOME, the passwd fallback) and the unchanged decision. Nothing is missing for the approved rule. The P3 vectors above have no tests, by design of the rule.",
    "Committed signals.jsonl: the only match for the home pattern (line 636) is a placeholder ('-home-<user>-...') inside an approval question, not a real path. The evidence folder has no hit.",
    "Paths in this report are repo-relative on purpose, so that pasting it into the handoff adds no home path."
  ],
  "sast_triage": [],
  "verdict": "CHANGES_REQUIRED"
}
```

### 2026-12-15T14:01:35+00:00 — security-reviewer <!-- agent-json:ce2d79fb4f -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "home path and OS username in scope_block detail.path",
      "dimension": "data-protection",
      "evidence": "Residual risk, accepted as a follow-up. redact_home matches only the literal HOME text, with no resolve or normalisation (line 236 says so on purpose). So other spellings of the home are recorded raw in the committed signals.jsonl: '/home/u/../u/x', '//home/u/x', or a symlinked home reached through its target. Today's main input is an absolute file_path that Claude Code builds, and the owner approved the 'raw text, no resolve' rule, so this is hardening, not a broken invariant. It is acceptable as the proposed follow-up routed to #111.",
      "location": "template/.harness/bin/commands/hooks/guard.py:241",
      "owasp": "A09:2021-Security Logging and Monitoring Failures",
      "remediation": "In the follow-up, also redact os.path.normpath(raw) and the resolved spelling of HOME, or record outside-repo paths only as '<outside repo>' plus a hash.",
      "severity": "P3"
    },
    {
      "data_at_risk": "home path and OS username in scope_block detail.path",
      "dimension": "data-protection",
      "evidence": "Residual risk, accepted as a follow-up. _home() follows HOME, and falls back to the passwd home only when HOME is unset or empty. If HOME points somewhere other than the account's passwd home (sudo -E, containers, CI), paths under the passwd home are recorded raw. This is uncommon on the developer machines that commit signals.jsonl. It is acceptable to route it to #111.",
      "location": "template/.harness/bin/commands/hooks/guard.py:238",
      "owasp": "A09:2021-Security Logging and Monitoring Failures",
      "remediation": "In the follow-up, redact both HOME and pwd.getpwuid(os.getuid()).pw_dir when they differ, each under the same whole-segment rules.",
      "severity": "P3"
    },
    {
      "data_at_risk": "OS username / home path",
      "dimension": "data-protection",
      "evidence": "Note: this file is not part of the WF-124 diff and already existed. While checking the username across work/, I found 19 occurrences of the real OS username in this earlier ticket's handoff. That is the class of leak that #111 (the history audit before going public) targets. It is not a blocker for WF-124.",
      "location": "work/handoffs/harness/WF-101-bench-ab.md",
      "owasp": "A09:2021-Security Logging and Monitoring Failures",
      "remediation": "Add work/handoffs/harness/WF-101-bench-ab.md to the #111 history audit: replace the home with ~ and the username with <user>, and purge the history before going public.",
      "severity": "P3"
    }
  ],
  "sast_triage": [
    {
      "id": "n/a",
      "notes": "No scanner is configured (work/handoffs/harness/evidence/WF-124/gate-security.txt), so there is nothing to triage. The review was done by hand. First-round P2 is fixed: grepping for the real username finds nothing in work/handoffs/harness/WF-124-guard-home-path.md, work/handoffs/harness/evidence/WF-124/ or work/signals/signals.jsonl. The '/home/...' strings left in them are only made-up placeholders ('/home/al', '/home/jo doe', '/home/john.doe', '<tmp>/home/zq7user', '-home-<user>-'). First-round P3 fail-open is fixed: guard.py:361-367 wraps block_detail in try/except Exception. On a failure nothing is recorded and main returns the decided code (2). _emit_block (guard.py:291-312) was already best-effort. tests/test_guard_home_ac04.py:30-37 patches block_detail to raise RuntimeError and asserts main returns 2, so it pins the fix. Commit df12b3d's dashed-home rows at the start and at the end of a path match the regex at guard.py:243 ('(?:^|(?<=[/-]))' ... '(?=[-/]|$)'). The two residual risks are not regressions; they go beyond the approved rule, and routing them to #111 as follow-ups is acceptable.",
      "tool": "none",
      "verdict": "FALSE_POSITIVE"
    }
  ],
  "verdict": "PASS"
}
```

## Post-mortem
### What went well
- Working every example row by hand at the plan gate (three rounds) left GREEN at one attempt.
- The security review caught a fail-open path (a crash while recording allowed the write) that predates this ticket.

### What went wrong
- I leaked private details into this ticket's own handoff twice: real folder names (a full name, a private project) as evidence for the dashed form, and absolute home paths inside pasted reviewer JSON. Both were caught by reviewers before any commit.

### Lessons
- Evidence about the local machine is redacted before it is written anywhere in `work/`; reviewer JSON pasted into a handoff is grepped for the home and the username at once, not only at the chore PR.
- A privacy rule needs rows at its boundaries (start and end of text, root and relative values), or half of it is deletion-insensitive.

### Memory queue
- `repo-going-public.md`: WF-124 done (guard records `~`); FU-1..3 on #111; #150 is the scratchpad layout. Reviewer agents quote absolute paths: redact a handoff as soon as a verdict is pasted.
