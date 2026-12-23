# WF-170: Tools: run_capture records exact execution identity

## Consumer Summary
`python3 tools/run_capture.py <transcript> --project <dir> [--runs-dir private/runs] [--skill-owner <dir>] [--variant-from <dir>] [--git-timeout 30]` writes one run record (`run.md`, `meta.json`) per Claude Code session. Exit 0 on a write, 2 on a refusal (`run_capture: <transcript> <reason>` on stderr, nothing written).
- `meta.json` gains `repository_root` (verbatim resolved `git rev-parse --show-toplevel` of `--project`), `repository_key` (`<sanitized folder name>-<sha256(root)[:16]>`) and `skill_owner_root` (verbatim top level of `--skill-owner`, or null). Every other meta value and `run.md` are redacted; these two roots are the only verbatim paths.
- Refusals, all checked before any write: the project or skill owner is not in Git; the transcript calls more than one skill; the session is already captured in `--runs-dir` (capture once, no replace); the skill folder (any file or folder mtime, or its last commit `%ct`) changed after the transcript's first timestamp (no zone → UTC).
- Gotcha: when the top level or `--project` is a home folder itself, the folder name, `project` and the key's name part read `home` (`public_name`), never the owner's name.
- Gotcha: every caller's project must be a Git repository with the skill committed before the run; WF-163's "a repeat capture replaces" is superseded.
- Helpers: `skill_calls`, `first_time`, `git_root`, `repository_key`, `public_name`, `changed_after`, `already_captured` in `tools/run_capture.py`; test fixtures `tests/run_capture_support.py` (`Case`, `init_repo`, `set_back`, `BEFORE`).
- Follow-ups: see `## Follow-ups` (bench timeout → WF-172; `--runs-dir` not checked to be Git-ignored → comment on WF-168).

## Context
`tools/run_capture.py` (WF-163) gains the execution identity in `meta.json` (`repository_root`, `repository_key`, `skill_owner_root`) and three refusals: more than one skill call, a skill changed after the run, a session already captured. Source: issue #161, the Home Repo's run-feedback contract. Draft ACs, routes and the WF-163 tests that change: `work/handoffs/harness/evidence/WF-170/draft-acs.md`.

## Plan
Not structural: one existing stdlib script gains functions and fields; no new module, layer, schema file or ADR, so no architecture-reviewer. Tests: one file per AC, `tests/test_run_capture_wf170_ac0N.py`, tagged `@ac(WF-170:AC-0N)`, driven as a subprocess through `run_capture_support.Case`.

Order inside `write_record` (all checks before any write): `identity` (skill calls, session, T) → `git_root(--project)` and `git_root(--skill-owner)` → `already_captured(runs_dir, session)` → `changed_after(project, skill, T)` → stamp → write. Refusals are `ValueError`, exit 2 with `run_capture: <transcript> <reason>`.

- [x] Support (before RED): `Case.setUp` makes the project a Git repository, first commit dated 2026-03-01T00:00:00Z (author and committer, passed per call), `set_back(path)` (recursive `os.utime`, folders included), `init_repo(path, date=...)` reused for second repositories; WF-163 ac04/ac05/ac06 tests adjusted as listed in the ticket.
- [x] AC-01: `git_root(path)` (`rev-parse --show-toplevel`, `Path.resolve()`, None outside Git → refusal "is not in a Git repository"); `repository_key(root)` = `re.sub(r"[^A-Za-z0-9._-]", "-", root.name)` + `-` + `sha256(str(root).encode()).hexdigest()[:16]`. Mutant `AC-01-key-hashes-basename`: `str(root).encode()` → `root.name.encode()`.
- [x] AC-02: meta written as `json.loads(redact(json.dumps(meta)))` with `repository_root`/`skill_owner_root` then set verbatim (key order kept by placeholders). Mutants `AC-02-no-redact-run-md` (`redact(render_run(...))` → `render_run(...)`) and `AC-02-project-verbatim` (after the verbatim roots, `public["project"] = str(root)`).
- [x] AC-03: `--skill-owner` → `git_root(owner)`, refusal outside Git; null without the flag. Mutant `AC-03-owner-from-project`: `git_root(skill_owner)` → `git_root(project)`.
- [x] AC-04: `skill_calls(lines, project)` (every typed command with a skill folder); more than one → refusal "calls more than one skill: a, b". Mutant `AC-04-first-call`: `if len(calls) > 1` → `if False`.
- [x] AC-05: `first_time(lines)` (first `fromisoformat` value, naive → UTC); `changed_after`: every file and folder of the skill folder (itself included) with `st_mtime > T` → its path relative to `--project`; else `git log -1 --format=%H %ct -- <skill folder>` with `%ct > T` → the commit; refusal "<what> changed after the run". Mutant `AC-05-no-commit-check`: the commit branch returns None.
- [x] AC-06: `already_captured(runs_dir, session)`: any `runs_dir/*/meta.json` with this `session_id` → refusal "session <id> is already captured in <folder name>"; runs before `changed_after`. Mutant `AC-06-repeat-replaces`: `already_captured` returns None.

## Impact Analysis
Touched: `tools/run_capture.py` (new functions `skill_calls`, `first_time`, `git_root`, `repository_key`, `already_captured`, `changed_after`; `identity`, `write_record`, `main`, the `meta.json` shape), `tests/run_capture_support.py`, WF-163 tests ac04/ac05/ac06, six new test files.

Riskiest points:
- Redaction is now per field, not over the whole `meta.json`: a slip leaks a home folder into a record (AC-02 pins every channel).
- Time comparison: file times are float seconds, commit `%ct` is integer seconds, T is an aware datetime; naive T read as UTC (AC-05 rows 9-10).
- Every capture now needs a Git repository: the WF-163 fixtures must all become repositories with dates before T, or every WF-163 test refuses.
- Behaviour change for callers: a repeat capture used to replace, now exits 2 (WF-163 AC-04 superseded, approved).

Blast radius: only `tools/run_capture.py` and its tests; no other code imports or runs it (grep). WF-165/WF-167/WF-168 depend on the record contract and are not started on this branch.

Dependency manifest (re-checked against the code; no new rows):
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| WF-163 (`tools/run_capture.py`) | Internal code | `dependencies` | yes, `619fc4e` on `origin/main` | proceed |
| `git` CLI | Infra / runtime | ACs 01, 03, 05 | already used by WF-163 | proceed |
| `hashlib`, `datetime` | stdlib | ACs 01, 05 | stdlib | proceed |

## Progress
- Load done. Normalize done: tdd-reviewer NEEDS_REVISION, then READY; ACs approved.
- [x] Support and WF-163 test adjustments (in commit `a6a4bff`); the WF-163 suite stayed at 19 tests OK.
- [x] RED: `h trace WF-170 --expect red` ok, every failure an AssertionError; tdd-reviewer RED READY (two non-blocking notes applied: a zone-data guard on AC-05 row 10, the exact folder refusal on rows 3-4).
- [x] GREEN: AC-01 `a6a4bff`, AC-02 `275b155`, AC-03 `0d35cea`, AC-04 `6ef251f` (+ docstring `d00291e`), AC-05 `7297497`, AC-06 `7afd756`; each was green on the first `h commit` (no AC attempt spent on red).
- [x] G0 `h trace WF-170` exit 0; G0-scope `h scopecheck` ok, no violations; G0b `h gate g0b` exit 0 (769 tests OK, 34 skipped; selftest 471 OK; re-run after the G2 fixes).
- [x] G1: N/A (not configured). The seven pin+mutant breaks are saved in `mutants/WF-170-AC-NN-*.diff`, and each is `killed` by `h mutant WF-170 --ac AC-NN --diff <diff> --test tests/test_run_capture_wf170_ac0N.py` (regenerated against HEAD after the G2 fixes).
- [x] G2 reviews: tdd-reviewer final NEEDS_REVISION (blocking: the `refused()` helper of AC-05 returned before its "writes nothing" assertions) → fixed `a6f3d26`, plus three added tests (variant-branch redaction, an unreadable meta.json, a dated non-ISO timestamp) → READY. security-reviewer CHANGES_REQUIRED (P2: a home folder as the top level leaked its owner's name into `repository_key`, `project` and the folder name; P3: redaction over JSON text) → fixed `eaa0e21` (`public_name()`, per-value redaction) → PASS, with one deferred P3 (see Follow-ups). `h verdict require WF-170 tdd-reviewer security-reviewer --phase g2` exit 0.
- [x] Rebased onto `origin/main` `e5850c7` (WF-165) with no conflicts; the branch commits are now AC-01 `253992b`, AC-02 `476b9fe`, AC-03 `8e7dc7c`, AC-04 `79f946d` (+ `21e24ea`), AC-05 `e614e12`, AC-06 `7840aa0`, G2 fixes `93d6c35`, `1ecc6a0`, `1fb5e0b` (HEAD). The hashes above are from before the rebase.
- [x] Cross-family review (review 6483090058 on `ecb80a6`; first attempt blocked by Codex approvals, pause 8e82a93764ca, answer A: retry once with the read-only CODEX_HOME): 3 findings, all fixed. F-01 security (a home folder named with a space leaked its name; escalated, pause cd46def9e32a, answer A) → `6dd99a9`; F-02 regression (a symlinked skill file's target edited after T) → `8956720`; F-03 requirements (a date-only timestamp taken as T) → `d35f24e`. Dispositions comment 8000749392; final head `6dd99a9` recorded. G0 and scopecheck ok after the fixes; the AC-02 and AC-05 mutants are still killed.
- [x] Close: rebased onto `27962e5` (head `ecb80a6`), scopecheck ok, merge base ok, `h audit` ok; PR #168 opened; `in_review`.
- [x] G2 full gate on `1fb5e0b` (pause 739402750c05, answer A: re-run when the load is lower): `h gate g0b WF-170` exit 0 (780 tests OK, 34 skipped; selftest 471 OK), then `h gate full WF-170` exit 0, `G2: GREEN`. The two earlier red runs were `test_bench_bad_ac01` timing out under fleet load (Follow-ups).

## Current state
`done`. PR #168 merged as `0d47eac` (merge pause da7202e4ae48 resolved `merged`); guard released by `h review finalize`. Memory queue applied (both lessons folded into `macos-test-suite-quirks.md`; the approved read-only Codex home noted in `gh-accounts.md`).

## Do-NOT-redo
- Branch `feat/WF-170-run-capture-identity` cut from `origin/main` `d67abc9`.

## Next steps
None for WF-170. Follow-ups: WF-172, comment on WF-168.

## Resume with
`/ticket-run WF-170`

## Environment & constraints
Stdlib only; tests drive the script as a subprocess; made-up homes under the scratch folder.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | pause 739402750c05 (`tests/test_bench_bad_ac01.py` 300 s selftest timeout at `tests/bench_harness_support.py:159`, red twice under fleet load: `evidence/WF-170/g2-full-run1-timeout.log`, `g0b-run3-timeout.log`; passes alone: `bench-bad-ac01-alone-pass.log`) | `new_ticket` | WF-172 |
| FU-2 | security-reviewer G2, deferred P3: `--runs-dir` is not checked to be Git-ignored, so the verbatim roots could be committed from a tracked folder; fix: inside a work tree require `git check-ignore -q <runs_dir>`, else exit 2 | `comment_on WF-168` (not started, hardens the same script and depends on WF-170) | WF-168 |

## Agent Outputs

### 2026-12-23T10:25:13+00:00 — tdd-reviewer <!-- agent-json:61a5691ac4 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "Clones made with `git clone` get working-tree file and folder times of 'now', which is after the fixture T (2026-03-04). Under AC-05 every capture from a clone would then be refused. The test has to call set_back on each clone's skill folders (top level and subfolder), but the AC and the support plan only cover the Case project.",
        "'each with the skill folder' plus 'a subfolder of it that holds the skill folder' means each clone needs two skill folders (top level and subfolder). Say so in the Given."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Given: '... each clone holds .claude/skills/project-vision/ at its top level and under sub/, with every file and folder time set back before T'.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "The channel table covers meta.json, run.md, names and stdout. It leaves out stderr. AC-05 refusals name a changed file path on stderr, which can carry an execution root under /Users/<name>. State whether stderr is out of scope (like stdout) or redacted.",
        "Then 'each home prefix reads [PRIVATE]' needs the concrete expected strings. Writes under the execution root are shown relative to the project, so only paths outside it (for example /home/bob/...) are expected to read [PRIVATE]/..."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add a row: 'stderr of a refused run (AC-05 row 2): not scanned, it goes to the caller's terminal and is not a record' (or 'neither alice nor bob'). List the expected run.md strings, for example '[PRIVATE]/notes/Y.md'.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "'skill call' is defined only by the rows. Say that a skill call is a typed <command-name> whose name has a folder under .claude/skills/, and whether a model-issued Skill tool_use counts.",
        "'nothing is written' should be pinned the way AC-01 pins it: runs dir absent and scratch listing unchanged.",
        "Edge case with no row: a skill call followed by a command with no skill folder (for example /no-such) should still be captured."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add a row: '/project-vision then /no-such-skill: captured, skill = project-vision'. Add the definition sentence and the nothing-written pin.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "No row shows that a change outside the skill folder is still captured. An implementation that refuses when HEAD's committer date is after T, or that checks times across the whole project, passes all six rows. That over-refusal blocks the most common real case: the user keeps committing elsewhere after the run.",
        "The T definition reads a zone-less timestamp as UTC and compares it with git commit dates that carry offsets, but every fixture uses 'Z'. No row checks an offset or zone-less T, so a naive-versus-aware comparison (TypeError) or a local-time reading goes unseen.",
        "'names that file' / 'names the folder': say whether the stderr name is relative to the skill folder or absolute."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add row 7: 'a commit with committer date after T touching only README.md outside the skill folder (skill files and folders set back): captured, dirty false'. Add row 8: 'a file outside the skill folder modified after T: captured'. Add row 9: 'transcript first timestamp 2026-03-05T13:30:00+14:00 (the same instant as T) with a skill file time 1 minute after that instant: refused'. Optionally add a zone-less variant read as UTC.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "If 'already captured' is detected through record_folder's base-name candidates (tools/run_capture.py:167-175), it misses the same session captured under the same runs dir with a different --project basename (a subfolder). The folder base differs, so a second record is written. AC-01 avoids this case by using a second runs dir.",
        "Row 3 (skill edited after the first capture) only passes if the already-captured check runs before the AC-05 changed-after-run check. The expected message pins this order, which is good. Keep that row explicit."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add a row: 'the same transcript with --project a subfolder holding the skill folder, same runs dir: exit 2, already captured, one record folder'.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "No row for a change outside the skill folder (a commit after T touching other paths, a file elsewhere in the project modified after T). The over-refusal mutant (check HEAD date or whole-project times) survives every planned row.",
      "suggested_name": "test_a_commit_after_the_run_outside_the_skill_folder_is_still_captured",
      "target": "tools/run_capture.py (AC-05 change-after-run check)"
    },
    {
      "blocking": true,
      "missing": "The plan derives the repository_key format and the identity and redaction contract from issue #161 and the Home Repo's docs/specs/run-feedback.md and docs/run-feedback.md (section 'Repository and record contract for WF-163'). None of these can be opened in the checkout: work/handoffs/harness/evidence/WF-170/ holds only draft-acs.md. Copy the cited contract section to work/handoffs/harness/evidence/WF-170/ (for example home-repo-run-feedback-contract.md) so the key format can be checked against its source.",
      "suggested_name": null,
      "target": "work/tickets/WF-170.md:13 (cited sources)"
    },
    {
      "blocking": false,
      "missing": "No row with an offset or zone-less first timestamp. Comparing T with commit dates and file times is untested beyond 'Z'.",
      "suggested_name": "test_an_offset_timestamp_is_compared_as_the_same_instant",
      "target": "tools/run_capture.py (T parsing)"
    },
    {
      "blocking": false,
      "missing": "The draft's list of changed WF-163 tests is incomplete. test_an_edited_skill_file_is_dirty_and_changes_the_hash calls stamp() twice on the same runs dir and will be refused by WF-170 AC-06, so it needs two runs dirs. test_an_untracked_file_in_the_skill_folder_is_dirty adds a file now, which moves the folder time after T and gets it refused by AC-05, so it needs set_back on the new file and its folder. Every test that calls self.init_repo(self.project) (lines 18, 26, 36, 42, 56) re-commits on a project Case already made a repo. 'commit' with nothing to commit fails the assert in run_capture_support.git, and a new commit would be dated after T. Drop those calls or make init_repo idempotent with fixed dates.",
      "suggested_name": null,
      "target": "tests/test_run_capture_ac06.py:24-32,34-38 (WF-163 AC-06)"
    },
    {
      "blocking": false,
      "missing": "The rows create project/x and .claude/skills/real after T. They are refusal rows, so this is harmless. Check that each still fails for its own reason (no skill call, bad name), not for 'changed after the run'. The assertions only check exit 2 and the transcript name, so a wrong-reason refusal would pass silently. Consider asserting the WF-163 reason text per row.",
      "suggested_name": null,
      "target": "tests/test_run_capture_ac05.py:15-16 (WF-163 AC-05 rows)"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/run_capture_support.py:58-121. Case does not init a repo today. GIT_AUTHOR_DATE and GIT_COMMITTER_DATE are in ELSEWHERE (line 25) and stripped from self.env, so the fixed dates must be passed explicitly to the commit call. init_repo (line 113) must accept a date and tolerate an already-initialised repo.",
      "requirement": "Case project as a Git repository with author and committer date fixed before 2026-03-01T00:00:00Z, and skill file and folder times set back",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned in tests/run_capture_support.py. Also needed by AC-01 for the cloned repositories and by AC-05 rows 3 to 6.",
      "requirement": "set_back(path) helper: recursive os.utime of files and folders to a time before T",
      "status": "MISSING"
    },
    {
      "notes": "tests/run_capture_support.py. GIT_CEILING_DIRECTORIES=self.tmp already keeps nested repos hermetic.",
      "requirement": "Helper for a second Git repository (AC-01 clone at another made-up path, AC-03 skill owner, AC-02 <scratch>/Users/alice and <scratch>/home/bob layout)",
      "status": "MISSING"
    },
    {
      "notes": "The draft does not name the files. [ac] run (.harness/config.toml:33) runs whole files, so use for example tests/test_run_capture_wf170_ac01.py ... _ac06.py. The two tests moved out of tests/test_run_capture_ac04.py (WF-163 AC-04) go into the WF-170 AC-06 file, tagged @ac(WF-170:AC-06).",
      "requirement": "WF-170 test files distinct from WF-163's tests/test_run_capture_ac0N.py, one WF-170 AC per file",
      "status": "MISSING"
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

### 2026-12-23T10:26:55+00:00 — tdd-reviewer <!-- agent-json:eda9cd42c9 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "Non-blocking: rows 3 and 4 also meet the AC-05 'changed after the run' condition (an edited skill file; a subfolder whose skill folder may not be set back). Because they must say 'already captured', the already-captured check has to run before the change check. The ordering is implied but not written down."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "State in AC-06 that the already-captured check runs before the change check, and that the row 4 subfolder's skill folder is set back before T, so the row fails only for its own reason",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "The ticket body's AC section still has the superseded wording (for example AC-04 has three rows and AC-05 has five). Approval should copy draft-acs.md into the ticket, so that h trace and the final traceability check run against the approved ACs.",
      "suggested_name": null,
      "target": "work/tickets/WF-170.md"
    },
    {
      "blocking": false,
      "missing": "write_record currently passes the whole meta.json through redact() (line 199). The AC-02 'verbatim root' rows will only pass if redaction is applied per field. This is expected RED behaviour, noted so the GREEN plan does not keep the whole-document redact.",
      "suggested_name": "test_meta_roots_verbatim_other_fields_redacted",
      "target": "tools/run_capture.py::write_record"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/run_capture_support.py: init_repo exists (line 113), and the env already sets GIT_CEILING_DIRECTORIES to the scratch folder (line 76), so the 'outside any Git repository' rows are hermetic. The dated commit and set_back are planned in draft-acs.md and are within allowed_paths.",
      "requirement": "Case project as a Git repository with a fixed first-commit author and committer date (2026-03-01T00:00:00Z), plus a set_back(path) helper and a dated init_repo for second repositories",
      "status": "INCOMPLETE"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-170/issue-161-capture-contract.md and draft-acs.md are both present in the checkout",
      "requirement": "Evidence the plan cites",
      "status": "EXISTS"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md has no active items: S-01 appears only inside the HTML example comment, so no sweep ids need a recorded result",
      "requirement": "Scope sweep results",
      "status": "EXISTS"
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

### 2026-12-23T10:44:49+00:00 — tdd-reviewer <!-- agent-json:828e79f771 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Non-blocking. Unlike WF-163 AC-01 (tests/test_run_capture_ac01.py:16-19), row 10 does not check that the host has zone data. If the host cannot resolve TZ=America/Los_Angeles, the process falls back to UTC. The local-time mutant (a naive T read in local time) then refuses exactly like the correct code, so row 10 stays green under that mutant. On a host with zone data, row 10 does tell the two apart: a local reading gives T = 07:30Z, which is after LATER = 23:31Z, so the row would be captured and the test would fail.",
      "suggested_name": "test_row_10_a_t_without_a_zone_is_read_as_utc (add the same fromtimestamp host-zone assertion used in WF-163 AC-01)",
      "target": "tests/test_run_capture_wf170_ac05.py:90-94 (row 10)"
    },
    {
      "blocking": false,
      "missing": "Non-blocking. FOLDER='.claude/skills/project-vision' is checked as a substring, so it would also match a file path under the folder. Rows 3 and 4 therefore cannot tell 'names the folder' apart from 'names a file in it'. A files-only check is still killed, because in both rows every file is set back and the row would be captured. The gap only concerns how exactly the message names the path.",
      "suggested_name": "assert the named path is followed by a non-'/' character, or compare the exact refusal line",
      "target": "tests/test_run_capture_wf170_ac05.py:47-57 (rows 3, 4)"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/run_capture_support.py:98-99, 135-145. Dates 2026-03-01 < T 2026-03-04T23:30Z. The index stat drift after set_back only forces a rehash, so status stays clean.",
      "requirement": "Case project is a git repo, commit dated BEFORE (author and committer passed explicitly, ELSEWHERE strips the env dates)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_capture_support.py:63-66. Sets the path itself plus rglob('*'). pathlib rglob includes dot entries, so set_back(path/'.claude') reaches every folder under it (AC-01 pilot, :25-26).",
      "requirement": "set_back covering folders",
      "status": "EXISTS"
    },
    {
      "notes": "repo_at (:147-153), capture/capture_ok/folders/only_record take runs= (:106-127). Every repeat capture in the WF-163 ac06 and WF-170 ac01/ac03/ac04 tests uses a fresh runs dir, so capture-once does not trip them after GREEN.",
      "requirement": "second repository helper and per-call runs dir",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "notes": [
    "Named mutants: every test kills its AC's named mutant. AC-01 key-hashes-basename: assertNotEqual of the two clone keys plus the exact sha16(root) check (ac01.py:47,51). AC-02 no-redact-run-md: byte scan plus the [PRIVATE] strings (ac02.py:53-58). AC-02 project-verbatim: the scan of every non-verbatim key (ac02.py:47-49). AC-03 owner-from-project: skill_owner_root == owner top level (ac03.py:22). AC-04 first-call: rows 1-2 would exit 0 (ac04.py:34). AC-05 no-commit-check: in row 5 the files are set back after the commit dated 2026-03-05T00:00Z, so only the commit check refuses (ac05.py:59-64). AC-06 repeat-replaces: all four repeat rows would exit 0. The subfolder row would write a second '-sub' folder, and the skill-edit row also pins that the already-captured check runs before the change check (ac06.py:38-48).",
    "Rows 9 and 10 do distinguish the zone handling. Row 9 (+14:00) kills a mutant that drops the offset: it reads T as 2026-03-05T13:30Z, after LATER, so the row is captured. Row 10 kills a reading in local time under the America/Los_Angeles zone (PST, before the 2026-03-08 DST switch), subject to the zone-data caveat above.",
    "Negative claims are all checked from outside the script. 'Writes nothing': the runs dir is absent and the top-level scratch listing is unchanged (the AC's own definition). 'Byte-identical': meta.json and run.md are read directly. Redaction: raw run.md bytes, the meta.json keys and the os.walk names.",
    "Each new file carries exactly one WF-170 AC tag. No test errors on import, fixture or collection, and each test has its own mkdtemp, so the tests are hermetic.",
    "WF-163 tests after GREEN: no WF-163 fixture types two skill calls (ac01 uses /model then the skill). The ac05 rows refuse at identity, and the added assertNotIn 'changed after the run' pins that. ac03 scans for 'alice', which is absent from the scratch repository_root. The ac06 fsmonitor timeout still trips in git status, and the new rev-parse and log calls do not consult fsmonitor."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-23T11:33:31+00:00 — tdd-reviewer <!-- agent-json:0b7ba2766d -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "deletion-insensitive: test_row_2/3/4/5/9/10 (WF-170 AC-05) stay green if the record is written before the refusal is raised (for example, moving tools/run_capture.py:253-255 below :265). The 'writes nothing' checks in tests/test_run_capture_wf170_ac05.py:35-36 come after `return done.stderr` at :34, so they never run, and `before` at :28 is never used. AC-05's Then says each refused row 'writes nothing', and no AC-05 test checks it. The saved AC-05 mutant (commit-check removal) does not test this claim.",
      "suggested_name": "move the two assertions above the return in refused(); a mutant that writes the record before the change check must then fail rows 2-5, 9 and 10",
      "target": "tests/test_run_capture_wf170_ac05.py::ChangedAfter.refused"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_run_capture_wf170_ac02.py::Private.test_no_other_key_or_value_of_meta_json_holds_an_owner (and WF-163 tests/test_run_capture_ac03.py) stay green without tools/run_capture.py:262. No fixture puts a home path into a non-root meta field. One can reach a field: variant_branch from --variant-from, for example a branch named `x/home/bob`. The saved project-verbatim mutant only checks a value assigned after redaction. It does not check that redaction still runs.",
      "suggested_name": "test_a_variant_branch_naming_a_home_directory_is_redacted_in_meta_json",
      "target": "tools/run_capture.py:262 (write_record, redaction of the non-identity meta fields)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test leaves a malformed or non-object meta.json in the runs dir. Without the try/except, a bad sibling record would crash the capture (exit 1) instead of letting it go ahead.",
      "suggested_name": "test_an_unreadable_meta_json_in_the_runs_dir_does_not_block_a_new_session",
      "target": "tools/run_capture.py:208-209 (already_captured skips an unreadable meta.json)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: the existing tests only use timestamps that fail the DATE prefilter ('../../docs'). No test has a value like '2026-03-04 not-a-time' followed by a valid timestamp, so removing the except-continue (which would refuse instead of passing to the next line, against the AC definition of T) stays green.",
      "suggested_name": "test_a_date_prefixed_timestamp_that_is_not_iso_is_passed_over_for_the_next_one",
      "target": "tools/run_capture.py:68-71 (first_time skips a date-prefixed timestamp that is not ISO 8601)"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/run_capture_support.py:63-155; one test file per AC (tests/test_run_capture_wf170_ac01..06.py), each test tagged @ac(WF-170:AC-NN)",
      "requirement": "git-backed Case fixture with commits dated before T, set_back(), commit_all(), repo_at() (tests/run_capture_support.py)",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": "Deletion check, guard by guard. Each of these makes a selected test fail when deleted or inverted: the multi-call refusal (run_capture.py:231-232; AC-04 rows 1-2), the project-not-in-repo refusal (:245-246; AC-01 outside test, which expects exit 2 and nothing written), the owner-not-in-repo refusal (:248-249; AC-03), the already-captured refusal (:250-252; AC-06, record bytes and folder count checked; it must run before :253, see test_after_a_skill_edit_it_says_already_captured_not_changed), the change check's per-file and folder-first mtime loop (AC-05 rows 2, 3, 4), the commit check and its pathspec (rows 5 and 7), UTC for a zoneless T (row 10, TZ=America/Los_Angeles with a zone-data guard), the root-hash key (AC-01 clones), and the verbatim roots outside redaction (AC-02). The `refused` dead code is the one blocking gap. Traceability: every WF-170 AC has a tagged test. The remaining WF-163 tags map to WF-163 ACs. The WF-163 tests removed or changed match the plan section in work/tickets/WF-170.md:106-110. AGENTS.md declares no coverage floor. R-01..R-03 in .harness/checklists/review-focus.md are untouched (no layer imports, no private/ content, no guard change).",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-23T11:33:40+00:00 — security-reviewer <!-- agent-json:5c52c3287e -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "meta.json repository_key, meta.json project, the record folder name, and the caller's <repository-key> runs folder (home-directory owner name)",
      "dimension": "data-protection",
      "evidence": "repository_key() builds the key from root.name, the bare basename. redact() only matches the pattern /(?:Users|home)/<name> (line 24), and a bare basename has no leading slash, so redaction never reaches it. If the repository's top level is the home directory itself (for example a dotfiles repo at /Users/alice), the basename is 'alice', so repository_key = 'alice-<16 hex>' passes through the redact round-trip at line 262 untouched. That breaks the AC-02 / D1 invariant: no owner name in any meta.json field except the two verbatim roots. The ticket's caller contract also uses this key as a folder name (<home>/private/runs/<repository-key>), so the owner name reaches a folder name too. The same gap applies to project.name, which feeds the 'project' field (line 257) and the record folder name (line 264) when --project is the home directory. That part predates this ticket (WF-163), but this ticket's invariant explicitly covers it. AC-02's fixture uses <scratch>/Users/alice/pilot, so the basename is 'pilot' and this case is never tested.",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-170/tools/run_capture.py:157",
      "owasp": "A01:2021-Broken Access Control",
      "remediation": "When the root, or --project, is itself a home directory (HOME.fullmatch(str(path))), replace its basename with a fixed placeholder (for example 'home') before it goes into repository_key, project or the folder name, or refuse with exit 2. Add an AC-02 row with a repository whose top level is <scratch>/Users/alice, and assert that 'alice' appears in no non-verbatim field and in no file or folder name.",
      "severity": "P2"
    },
    {
      "data_at_risk": "meta.json repository_root, skill_owner_root",
      "dimension": "data-protection",
      "evidence": "D1 keeps repository_root and skill_owner_root verbatim on the grounds that meta.json lives in a private, Git-ignored folder. Nothing in the tool checks that. --runs-dir defaults to the relative path private/runs, resolved from the current working directory, and any directory is accepted. Run from a repository that does not ignore private/, or given a tracked --runs-dir, the verbatim home paths land in a committable file.",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-170/tools/run_capture.py:275",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Before writing, if runs_dir is inside a Git work tree, require that `git check-ignore -q <runs_dir>` succeeds (list arguments, same timeout). Otherwise refuse with exit 2.",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "data-protection",
      "evidence": "Redaction runs on the serialised JSON text. HOME's [^/\\s]+ also matches the closing quote and comma, so any value that ends in /Users/<x> or /home/<x> is cut mid-string. A --variant-from branch such as 'feat/Users/x' is one example. Without indent the next character is a space, so the match swallows the quote and comma and json.loads raises ValueError. main() catches it and exits 2 before anything is written, so this fails closed and nothing leaks. It is a robustness gap in the redaction approach.",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-170/tools/run_capture.py:262",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Redact each string value separately, for example {k: redact(v) if isinstance(v, str) else v for k, v in meta.items()}, instead of the serialised text.",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "invariant-tests",
      "evidence": "refused() reaches `return done.stderr` at line 34, so the assertions after it never run: assertFalse(self.runs.exists()) at line 35 and the scratch-listing check at line 36. AC-05 requires that every refused row writes nothing, and no test checks that.",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-170/tests/test_run_capture_wf170_ac05.py:34",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Move `return done.stderr` after the two assertions.",
      "severity": "P3"
    }
  ],
  "notes": [
    "No scanner is configured (`h gate security WF-170` exit 0: 'security-scan: no scanner configured'), so there was nothing to triage.",
    "Injection: every git call uses list arguments with no shell (run_capture.py:145). User paths go in as cwd or after '--' (line 177, an absolute path, so no ':' pathspec magic). The skill name is checked against SAFE_NAME, the session id against SAFE_ID and the date against DATE before any of them builds a path (lines 20-22, 58, 66, 79). I found no traversal or option-injection path. The transcript timestamp is parsed only by datetime.fromisoformat.",
    "stderr: the changed-after-the-run message gives a path relative to the project or a commit hash (line 176, 181). The already-captured message gives only the folder name (line 252). AC-02 says stderr is not scanned.",
    "AC-02 tests (tests/test_run_capture_wf170_ac02.py) cover the four channels and the two verbatim roots. What they miss is the home-directory-as-root case in the P2 finding.",
    "review-focus.md R-02 (nothing from private/ committed): the diff adds no private/ content."
  ],
  "sast_triage": [],
  "verdict": "CHANGES_REQUIRED"
}
```

### 2026-12-23T11:37:02+00:00 — security-reviewer <!-- agent-json:18c036e0bf -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "meta.json repository_root, skill_owner_root",
      "dimension": "data-protection",
      "evidence": "Deferred on purpose, still open. D1 keeps repository_root and skill_owner_root verbatim on the grounds that meta.json sits in a private, Git-ignored folder. The tool does not check that: --runs-dir defaults to the relative path private/runs and accepts any directory. If it is run from a repository that does not ignore private/, or given a tracked --runs-dir, the verbatim home paths land in a file that can be committed. Refusing in that case would be new behaviour outside the approved ACs, and the caller picks the path, so this is fine as a follow-up ticket.",
      "location": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-170/tools/run_capture.py:281",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Follow-up ticket: if runs_dir is inside a Git work tree, require `git check-ignore -q <runs_dir>` to succeed (list arguments, same timeout), and otherwise refuse with exit 2.",
      "severity": "P3"
    }
  ],
  "notes": [
    "Scanner: none configured (`h gate security WF-170` exit 0, 'security-scan: no scanner configured'), so there was nothing to triage.",
    "Fixed (was P2), the home-folder basename: public_name() (tools/run_capture.py:142-144, HOME_FOLDER at line 25, anchored with $) now gives 'home' for repository_key (line 160), the 'project' field and the record folder name, so all three use it. The match is on pattern and errs safe: any path ending in /Users/<x> or /home/<x> is treated as a home folder. The new test test_a_repository_whose_top_level_is_a_home_folder_names_no_owner_outside_the_roots (repo at <scratch>/Users/carol) checks that 'carol' is in no non-verbatim field and no file or folder name, and that the key matches ^home-[0-9a-f]{16}$.",
    "Fixed (was P3), redaction per value: tools/run_capture.py:268 now redacts each string value. Every non-string value is an int, bool or None, none of which can hold a path. The verbatim roots are set after redaction (line 269), as D1 requires. The test for variant branch x/home/bob/try expects x[PRIVATE]/try, which matches the HOME regex.",
    "Fixed (was P3), the dead assertions in refused(): tests/test_run_capture_wf170_ac05.py:36 now returns after the runs-dir and scratch-listing checks, so AC-05's 'writes nothing' is now asserted.",
    "Also checked in the fix diff: the new AC-06 test with unreadable meta.json files ('{not json' and '[1]'). already_captured() catches ValueError and AttributeError, and record_folder() reads only the candidate folders, so neither file causes a crash or a false refusal.",
    "Unchanged and fine: git runs as a list of arguments with no shell, and user paths go in as cwd or after '--'. The skill name, session id and date are checked against SAFE_NAME, SAFE_ID and DATE before they build a path. Refusal messages on stderr give paths relative to the project, commit hashes or folder names."
  ],
  "sast_triage": [],
  "verdict": "PASS"
}
```

### 2026-12-23T11:37:03+00:00 — tdd-reviewer <!-- agent-json:477ef9b6a0 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [],
  "infrastructure": [
    {
      "notes": "one test file per AC (tests/test_run_capture_wf170_ac01..06.py), each test tagged @ac(WF-170:AC-NN)",
      "requirement": "git-backed Case fixture with commits dated before T, set_back(), commit_all(), repo_at() (tests/run_capture_support.py)",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": "I re-checked the four earlier findings against scratchpad/g2-fix.diff. All are closed, and each new or changed line has a test that fails when the line is deleted. (1) Blocking finding, closed: tests/test_run_capture_wf170_ac05.py::ChangedAfter.refused now asserts the runs dir is absent and the scratch listing is unchanged before it returns. A mutant that writes the record before the change check now fails rows 2-5, 9 and 10. (2) Closed: in tools/run_capture.py, meta redaction now runs per string value in write_record. Deleting it fails test_a_variant_branch_naming_a_home_directory_is_redacted_in_meta_json (tests/test_run_capture_wf170_ac02.py), which expects variant_branch 'x[PRIVATE]/try'. (3) Closed: deleting the try/except in already_captured fails test_an_unreadable_meta_json_in_the_runs_dir_does_not_block_another_session (tests/test_run_capture_wf170_ac06.py). The '{not json' and '[1]' files raise ValueError and AttributeError, and the s-2 capture scans every folder, so it reaches them and would exit 1 instead of 0. (4) Closed: deleting the except-continue in first_time fails test_a_dated_timestamp_that_is_not_iso_8601_is_passed_over_for_the_next_one (tests/test_run_capture_wf170_ac05.py). '2026-03-09 not a time' passes the DATE prefilter, so without the except the run is refused with exit 2; the test also checks that date stays 2026-03-04. New public_name() (tools/run_capture.py): test_a_repository_whose_top_level_is_a_home_folder_names_no_owner_outside_the_roots covers all three call sites. Each fails on its own when removed: repository_key fails the ^home-[0-9a-f]{16}$ check and puts 'carol' into the non-root meta; the meta 'project' field puts 'carol' in a value the per-value redact does not catch, since it has no slash; the folder name fails the names_in scan. One point for the human, not blocking: public_name changes the WF-163 folder-name and 'project' value only when the execution root is itself a home folder. That serves AC-02's 'every file and folder name' row, but the ticket's Description says the layout 'stays <date>-<skill>-<project>', so say so in the PR. I did not re-run the gates. I took h trace exit 0, scopecheck ok and the seven killed mutants from the coordinator's report.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
### What went wrong
- The tdd-reviewer final found the AC-05 `refused()` helper returned before its "writes nothing" assertions: the refusal rows passed without checking the write channel. Root cause: an early `return` in a shared test helper. Caught at G2, fixed in `1ecc6a0`.
- The security-reviewer found a home folder as the top level leaked its owner's name into `repository_key`, `project` and the folder name (P2), and that redaction ran over JSON text (P3). Root cause: the AC-02 Examples covered paths under a home folder, not the home folder itself. Caught at G2, fixed in `93d6c35`.
- `test_bench_bad_ac01` (out of scope) timed out twice under fleet load, costing two ~55 min gate runs and a pause.
### Finding files
none
### Missing automated checks
- `h mutant --test` accepted a module name and reported `baseline_red` instead of saying it needs a file path.
- Nothing flags a test helper that returns before its assertions (an early `return` in a helper that the rows call).
### Standards
- A redaction AC lists the root itself (a home folder as the top level) as an Examples row, not only paths under it.
### Expensive calls
- Each full G0b or `h gate full` took 50–60 min under fleet load; a red run in an out-of-scope bench test costs a full re-run.
### Instructions that changed nothing
none
### Missing information
none
### Memory queue
- macos-test-suite-quirks.md: under `/fleet` load, `test_bench_bad_ac01` can hit its 300 s selftest timeout; re-run alone before treating it as a regression.
- (new) harness-mutant-test-arg.md: `h mutant --test` takes a test file path, not a dotted module name (a module name gives `baseline_red`).
