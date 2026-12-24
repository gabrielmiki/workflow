# WF-167: Tools: convert collected run notes and the feedback log into run records

## Consumer Summary
`tools/run_backfill.py` (stdlib, standalone; nothing imports it) imports the feedback of runs made before run capture
existed into run records under `--runs-dir` (default `private/runs`), in the layout of `tools/run_capture.py`:
- `python3 tools/run_backfill.py notes <skill>-run-notes.md --project P [--runs-dir D] [--img F]...`: one record
  `<D>/<date>-<skill>-<P>/` with `meta.json` (`source: "notes"`, `session_id` from the header line `Session id of the
  original run`, the first `YYYY-MM-DD` of the header), `notes.md` (the file byte for byte) and one `note` item holding
  the `## 0. My feedback` body (trimmed), with the `--img` files that exist (a missing one is a stderr warning).
- `python3 tools/run_backfill.py log <file> --project P [--runs-dir D]`: one record per `## <skill>, <what> (YYYY-MM-DD)`
  section (`source: "log"`, `session_id` null, `what` verbatim), one item per paragraph, tagged by `tag_for` (`STARTS`:
  Liked:/Found by the skill: → liked, Rough spots/Faults seen → fault, Test ideas: → test-idea, Request → request, else
  note). Same-day sections of one skill get `-2`, `-3`.
- Exit 0 prints one record folder per line. Exit 2 prints `run_backfill: <file>: <reason>` and leaves `--runs-dir`
  byte-identical (folders it created are removed); items are written only by `tools/run_feedback.py` (subprocess).
Invariants and gotchas:
- `run_capture.write_record` owns the meta keys and `run_capture.already_captured` the session rule; run_backfill
  mirrors both (`IDENTITY`, `captured`) and tests compare them, so a change there fails these tests.
- The identity fields a backfill cannot know are null, including `repository_key`: the caller picks which repository
  group `--runs-dir` names.
- A log with no `## ` section exits 0 and prints nothing. A crash between two renames of a log import leaves the
  earlier records in place (a re-run then refuses with "already holds a record").
- `tag_for` is the approved AC-03 rule, a deliberate exception to issue #161's "no automatic classification".
- `notes.md` and `what` are kept verbatim, not redacted like run_capture's `run.md`: keep `--runs-dir` under `private/`.
Follow-ups: FU-1 → comment on WF-171 (`h ticket sync` defect); FU-2, FU-3 dropped.

## Context
`tools/run_backfill.py` (new) turns the author's collected `<skill>-run-notes.md` files and the feedback log into
run records under `--runs-dir`, in the folder layout of `tools/run_capture.py` (WF-163/WF-170) with feedback items
written by `tools/run_feedback.py` (WF-165). Dependency gate: pause `1d8a28725045`, answer "A: proceed now, treating
merged WF-165 and WF-170 as the contract; unknowable identity fields null, never guessed". Draft ACs and routes:
`work/handoffs/harness/evidence/WF-167/draft-acs.md`.

## Plan
Approved ACs: `work/tickets/WF-167.md` (pause `05baf2a73c0a`, "A: approve as drafted"). Every route is `pin+mutant`;
G1 is N/A (`[runtime]` not configured). Tests: one file per AC, `tests/test_run_backfill_ac0N.py`, tagged
`@ac(WF-167:AC-0N)`, driving the script as a subprocess (bytes in, bytes out) through `tests/run_backfill_support.py`,
which imports `png()` and `items()` from `tests/run_feedback_support.py`; AC-03 also calls `tag_for` directly (module
loaded with `importlib`).

Shape of `tools/run_backfill.py` (stdlib, standalone like its siblings; nothing imports it):
- `Refused(Exception)`: the stderr reason; `main` prints `run_backfill: <file>: <reason>`, exit 2.
- `SAFE_NAME` (same pattern as `run_capture.py`, defined locally: the tools import nothing from each other).
- `tag_for(paragraph)`: first `(prefix, tag)` of `STARTS` whose prefix the paragraph starts with, else `note`.
- `sections(text)`: `(heading line, body lines)` per `## ` heading; text before the first heading is the header.
- `paragraphs(lines)`: blocks between blank lines, each joined verbatim.
- `parse_notes(path, data)`: skill from `<skill>-run-notes.md`; session id = first `[A-Za-z0-9_-]+` after
  `Session id of the original run` in the header; date = first `YYYY-MM-DD` in the header; feedback = body of the
  section whose heading starts `## 0. My feedback`, blank lines at both ends removed (empty → no item).
- `parse_log(text)`: one record per heading `^## (?P<skill>[^,]+), (?P<what>.*) \((?P<date>YYYY-MM-DD)\)$`, skill
  checked against `SAFE_NAME`; one item per paragraph, `tag_for` each.
- `meta(...)`: the 16 keys of the AC (`source`, `what`, identity fields null).
- Checks before any write: `--project` safe; session id not in any `<runs-dir>/*/meta.json`; target folder free.
  Names inside one log import that clash get `-2`, `-3` (`unique_name`).
- `build(...)`: `tempfile.mkdtemp(prefix=".run_backfill-", dir=runs_dir)`, each record written there (`meta.json`,
  `notes.md`), each item by `run_feedback.py --tag T --run NAME --runs-dir STAGE --json [--img ...] -- TEXT`
  (subprocess, `sys.executable`); a non-zero writer exit → `Refused(<writer stderr>)`. Then `os.rename` each record
  into `runs_dir`, remove the stage. Any refusal removes the stage (and `runs_dir` if this run created it).
- `import_notes(path, project, runs_dir, images) -> Path`, `import_log(path, project, runs_dir) -> list[Path]`.

- [x] Support (RED): `run_backfill_support.Case` (scratch dir, `runs`, `run(*args)` subprocess, `tree()` snapshot of
  names and bytes with dot-entries, `notes_file(...)`, `log_file(...)`, `meta(folder)`).
- [x] AC-01: `import_notes` + `parse_notes`; fixture has a trailing-space line and ends in a blank line. Mutant
  `AC-01-notes-trimmed`: `(stage / "notes.md").write_bytes(data)` → `write_bytes(data.strip())`.
- [x] AC-02: `import_log` + `parse_log`. Mutant `AC-02-sections-merged`: in `sections` a heading opens a section only
  when none is open (`and not found`), so later headings and paragraphs join the first record (moved from `parse_log`,
  where no such branch exists in the code as written; same effect).
- [x] AC-03: `STARTS`, `tag_for`. Mutant `AC-03-test-idea-note`: `("Test ideas:", "test-idea")` →
  `("Test ideas:", "note")`.
- [x] AC-04: missing `--img` → `warn(...)` and skipped; existing ones passed to the writer. Mutant
  `AC-04-missing-aborts`: the `warn(...); continue` branch → `raise Refused(f"no image {name}")`.
- [x] AC-05: every refusal raised before `mkdtemp`, except the writer's own refusals (stage removed). Mutant
  `AC-05-no-session-check`: the `if session is None: raise Refused(...)` lines removed.
- [x] AC-06: `unique_name(base, taken)`. Mutant `AC-06-no-suffix`: `unique_name` returns `base`.
- [x] AC-07: a feedback text or paragraph that is empty or only whitespace sends no item (`if text.strip():`, the
  writer's own rule). Mutant `AC-07-empty-to-writer`: that guard dropped (an empty feedback text is sent as an item).
- [x] Promise (architecture-reviewer F-1): the AC-01 and AC-02 tests compare the meta.json key set with the keys
  `tools/run_capture.py::write_record` builds (read from its `meta = {...}` literal with `ast`) plus `what` and
  `source`, so a key added to one tool fails the other's tests.
- [x] Promise (architecture-reviewer, rename race): each target is re-checked right before its `os.rename`; a taken
  target or an `OSError` there is a refusal naming the records already placed.
- [x] Promise: a refusal leaves `--runs-dir` byte-identical, dot-entries included (AC-05 `tree()` check) — also when
  `--runs-dir` did not exist (it is not created).

## Impact Analysis
Touched: `tools/run_backfill.py` (new), `tests/run_backfill_support.py` (new), seven `tests/test_run_backfill_ac0N.py`
(new). Nothing existing changes: `tools/run_feedback.py` is run as a subprocess (its CLI is the contract), and
`tools/run_capture.py` only gives the folder layout and meta keys.

Riskiest points:
- The writer is a subprocess per item: its refusals (corrupt image, empty text) must become a clean exit 2 with the
  stage removed, never a half record. Covered by AC-05 and AC-07.
- The staging folder lives inside `--runs-dir` (same filesystem, so `os.rename` is atomic per record); it is a
  dot-folder whose records sit one level down (`.run_backfill-x/<name>/meta.json`), and
  `run_capture.already_captured` globs `*/meta.json` (one level), so a stage left by a crash never reads as a record.
- A log import renames several records one by one: a crash between two renames leaves the earlier ones in place
  (a re-run then refuses on "already"). Accepted; noted for the Consumer Summary.

Blast radius: none outside the new files. No foundation path, no harness code, no config.

Dependency manifest (from /ticket-load, re-checked against the code):
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| WF-163 folder layout | Internal code | dependencies | merged (PR #162) | proceed |
| WF-165 `run_feedback.py` CLI, `--json`, tags | Internal code | dependencies | merged (PR #166) | proceed |
| WF-170 meta keys incl. identity | Internal code | dependencies | merged (PR #168) | proceed |
| Issue #161 contract | Contract | ticket | answered: pause `1d8a28725045`, A | proceed |
| Python stdlib (`subprocess`, `tempfile`, `shutil`) | External package | AGENTS.md | yes | proceed |
| `tests/run_feedback_support.py` (`png`, `items`) | Internal code (test helper) | plan | present | proceed |

## Progress
- GREEN (2026-12-23), one gated commit per AC, each first attempt: AC-01 69e8151, AC-02 a5ca5d8, AC-03 cfe32c9,
  AC-04 9fd5544, AC-05 a9b82e2, AC-06 3e77a06, AC-07 29025b8 (AC-07 traced red before its guard, green after).
  clear-review fixes a39870c (`--ac AC-05`): notes skill name checked as a safe name, the missing-image warning printed
  only after every check, a runs dir this run created removed with `rmdir` (never another writer's files).
  clear-review verdict APPROVE; judgement calls: the EMPTY/ABSENT notes fixtures repeat in ac05/ac07; a log with no
  `## ` section exits 0 and prints nothing (no AC; for the Consumer Summary).
- Mutants saved under `work/handoffs/harness/mutants/WF-167-AC-0N-*.diff`; `h mutant WF-167 --ac AC-0N --diff <it>
  --test tests/test_run_backfill_ac0N.py` prints `"result": "killed"` for all seven.
- G2 review (diff `evidence/WF-167/g2-diff.patch`): architecture-reviewer APPROVE, 2 MINOR (parent folders of an
  absent `--runs-dir` left behind on a writer refusal; `captured()` a second copy of `run_capture.already_captured`);
  tdd-reviewer NEEDS_REVISION, 1 blocking (the cleanup of a runs dir the import created untested) + 5 advisories. All
  fixed in b783c2d (`--ac AC-05`, first attempt): `build` removes every folder of `--runs-dir` it created, deepest first,
  `rmdir` only; new tests for that (two levels), the empty target made before its rename, `captured` vs
  `already_captured` on one fixture, rows for an unsafe notes skill and for a refusal with a missing `--img` (one
  stderr line), reasons tightened to "already holds a record", AC-02 heading with a comma in `what`. Each new test
  checked to fail without its code. tdd-reviewer re-review READY; `h verdict require WF-167 tdd-reviewer
  architecture-reviewer --phase g2` exit 0. security-reviewer not run: no auth, crypto, tenancy, secrets or infra in
  the diff, and `[gates] security` is not configured (`evidence/WF-167/g2-security-scan.txt`). Mutants re-proven
  killed on b783c2d.
- G1: N/A (not configured): `[runtime]` is absent from `.harness/config.toml`; every AC's route is pin+mutant, proven above.
- RED (2026-12-23): `tests/run_backfill_support.py` + `tests/test_run_backfill_ac01..07.py`; `h trace WF-167 --expect red` ok, every failure an assertion (the script is absent). tdd-reviewer RED: READY, five advisories; four folded in (reason checked after the prefix, AC-04 path as given, AC-02/AC-06 use note paragraphs, AC-07 adds a zero-line section). Not folded: a second rename-race case that fills the target before the re-check (the current test covers the OSError branch only); GREEN keeps exactly one `os.rename` per record.
- [x] load: branch `feat/WF-167-run-backfill` from origin/main 16ae66e; dependency gate pause `1d8a28725045` → A
- [x] normalize: tdd-reviewer plan NEEDS_REVISION → folded → READY; approval pause `05baf2a73c0a` → A; guard armed
  (3 allowed_paths, 7 ACs, all pin+mutant)
- [x] plan: architecture-reviewer APPROVE (one MINOR, folded in as two promise items); `verdict require` exit 0 for both
- [x] RED, GREEN, G0–G2 (see the items above); close: Consumer Summary, Post-mortem, Follow-ups


## Current state
Done. PR #173 merged as 395d4c0 (merge pause `41605836130a` resolved `merged`); `h review finalize WF-167` set `done`
and released the guard. Cross-family review of 6d17228: F-01 rejected with evidence on the lead's delegated answer
(pause `f0145a1d1f1a`), F-02/F-03 fixed in 2572585, F-04 fixed in 7a20195; CI selftest pass on 2572585. Memory queue
applied (`ticket-id-vs-pr-number.md`). This handoff, the mutants, evidence, the WF-171 comment and the signals ship in
the `chore(WF-167): harness signals` PR.

## Do-NOT-redo
- The dependency gate is answered (A); do not ask it again.
- The ACs are approved (A, pause `05baf2a73c0a`); do not re-ask unless an AC's meaning changes.
- Do not run `h ticket sync WF-167` again: it posted to PR #167 (see Follow-ups).

## Next steps
1. none: the chore PR is the last step; the human merges it.

## Resume with
`/ticket-run WF-167`

## Environment & constraints
Stdlib only, Python 3.11+. No `experiments/` folder in this checkout: the formats come from the ticket text; tests
use made-up files.

## Follow-ups
Routing confirmed: pause `48d7bed4343e`, A. FU-1 filed in `work/tickets/comments/WF-171.md`.

| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | pause `1991b527d353` (`h ticket sync WF-167` posted to PR #167) | `comment_on WF-171` (a second occurrence, as evidence for the fix) | WF-171 |
| FU-2 | G2 tdd-reviewer minor: the empty-target test replaces `module.write_item` without restoring it | `drop: harmless, each test loads a fresh module` | — |
| FU-3 | clear-review judgement call: the EMPTY/ABSENT notes fixtures repeat in ac05 and ac07 | `drop: one AC per file is the rule; the repeat is two short literals` | — |

The PR #167 comment was deleted on the human's answer (pause `1991b527d353`, A): `gh api -X DELETE` exit 0, a later GET
returns 404.

## Agent Outputs

### 2026-12-23T18:20:29+00:00 — tdd-reviewer <!-- agent-json:f8fd24eabb -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The header 'a date YYYY-MM-DD' does not say which date is used when the header holds more than one.",
        "meta.json for a notes record does not say whether `what` is null or absent. AC-02 sets it for log records.",
        "The mutant is only killable if the fixture has bytes that a trim would remove. If a fixture already has no leading or trailing whitespace, the byte-identical check stays green under 'notes.md trimmed'."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Say 'the first YYYY-MM-DD in the header (before the first `## `)'. Add '`what` = null'. In the fixture plan, require that demo-run-notes.md ends with \"\\n\\n\" and has a trailing space on one line, so a strip()/rstrip() mutant changes the bytes.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "'identity fields null' should name the same field list as AC-01 so the assertion is concrete.",
        "The split of `<skill>, <what>` when `what` itself holds a comma is not stated (first comma or last)."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "List the null fields (repository_root ... variant_commit) or say 'the ten fields of AC-01'. State 'split on the first \", \"'.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Prefix matching is implicit. 'Request' with no colon also matches 'Requested ...', and case sensitivity is not stated.",
        "Lines before the first `## ` heading in the log (title, intro paragraphs) are not said to be ignored."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Say 'paragraph text starts with (case-sensitive str.startswith)'. Add 'text before the first `## ` heading is not imported'. Assert the item body inside the fence with run_feedback_support.items(), and assert the tag_for rows directly. The `Test ideas:` -> note mutant fails both.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "run_feedback.py validates image content (tools/run_feedback.py:195-205: PNG CRC/IHDR/IEND checks), so the existing PNG must be a real valid PNG. Use run_feedback_support.png().",
        "'stderr names the missing file' should say which string: the path as given on the command line."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Assert that the --img argument string appears in stderr. Assert that images/FB-01-1.png is byte-equal to the source, and that `![FB-01-1](images/FB-01-1.png)` is under the FB-01 header. The mutant (a missing image aborts the import) is killed by the exit-0 assertion.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "The refusal table has no row for a notes import whose `<date>-<skill>-<project>` folder already holds a record of a different session (for example one made by run_capture.py). The behaviour is unspecified: refuse, suffix (run_capture's record_folder uses base-<session id start>, tools/run_capture.py:220), or crash on the final rename into a non-empty folder.",
        "An empty `## 0. My feedback` section (or a log section with no paragraphs) is unspecified. run_feedback.py refuses empty text (tools/run_feedback.py:184-185), so the import would fail midway with run_feedback's message instead of the `run_backfill: <file>: <reason>` form.",
        "The 'runs-dir unchanged' check must be an outside observation: a recursive listing (names and bytes) of --runs-dir taken before and after, including dot-entries so that a leftover staging folder is seen."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add a row: 'notes | the record folder already holds a record of another session | already' (or state the suffix rule and test it). Add a row or a rule for an empty feedback section and an empty log section (refuse with reason 'empty', or write a record with no feedback.md). Snapshot with os.walk including hidden entries.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Assert each folder's meta.json `what` (morning, afternoon) so the test also checks which section lands where. The 'always the base name' mutant ends either in exit 2 or in one folder, and both fail the test.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "behaviour when <date>-<skill>-<project> already holds a record with a different session id is unspecified (refuse vs suffix vs traceback on the rename)",
      "suggested_name": "test_notes_refuses_folder_held_by_another_session",
      "target": "tools/run_backfill.py::import_notes"
    },
    {
      "blocking": true,
      "missing": "empty feedback section, or log section with no paragraphs: run_feedback refuses empty text (tools/run_feedback.py:184), so the outcome and its message are unspecified",
      "suggested_name": "test_empty_feedback_section_is_refused_and_nothing_written",
      "target": "tools/run_backfill.py::import_notes / import_log"
    },
    {
      "blocking": false,
      "missing": "skill parsed from a heading must be a safe folder-name part (no '/', '..'), like --project. A row such as '## ../x, y (2026-03-01)' should be refused as 'the heading line'",
      "suggested_name": "test_log_heading_with_unsafe_skill_is_refused",
      "target": "tools/run_backfill.py::import_log"
    },
    {
      "blocking": false,
      "missing": "the plan quotes issue #161 ('avoid creating a second competing writer'), an external source with no copy under work/handoffs/harness/evidence/WF-167/. Save the quoted passage there or drop the quote",
      "suggested_name": "evidence/WF-167/issue-161-excerpt.md",
      "target": "work/handoffs/harness/evidence/WF-167/draft-acs.md:10-11"
    }
  ],
  "infrastructure": [
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/tests/run_feedback_support.py (png(), items(), HEADER). Import it from tests/run_backfill_support.py and do not copy it.",
      "requirement": "valid PNG fixture and feedback.md item parser",
      "status": "EXISTS"
    },
    {
      "notes": "Planned in tests/run_backfill_support.py, which is in allowed_paths. Not a blocker for the plan, since it is created at RED.",
      "requirement": "run_backfill subprocess driver, made-up notes/log fixtures, and a runs-dir tree snapshot helper (including hidden entries)",
      "status": "MISSING"
    },
    {
      "notes": "Planned as one file per AC. Keep the tag_for unit rows of AC-03 in test_run_backfill_ac03.py so `[ac] run` stays per AC.",
      "requirement": "one test file per AC (tests/test_run_backfill_ac0N.py)",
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

### 2026-12-23T18:21:15+00:00 — tdd-reviewer <!-- agent-json:238e3a4ffb -->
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
      "issues": [
        "Rows 5 and 6 share the reason 'already'. A test can pass row 6 through the row-5 check only if row 6's fixture uses a different session id in the existing record, so the fixture must make that explicit."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "In the row-6 fixture, give the existing <date>-demo-pilot/meta.json a session_id that differs from the notes file's id.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "The named mutant (an empty section sent to the writer) only reaches the 'empty section' notes case and the empty log section. The 'absent section' case is not covered by it, which is acceptable because only one named broken variant is required."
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
      "blocking": false,
      "missing": "An empty (present but blank) `## 0. My feedback` section combined with `--img` is not specified. AC-05 row 4 covers only an absent section with --img, and AC-07 is without --img. The images have no item to attach to.",
      "suggested_name": "test_img_with_empty_feedback_section_is_refused",
      "target": "tools/run_backfill.py::import_notes"
    }
  ],
  "infrastructure": [
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/tests/run_feedback_support.py (png(), items()). Import it from tests/run_backfill_support.py.",
      "requirement": "valid PNG fixture and feedback.md item parser",
      "status": "EXISTS"
    },
    {
      "notes": "To be created at RED in tests/run_backfill_support.py, which is in allowed_paths.",
      "requirement": "run_backfill subprocess driver, made-up notes/log fixtures, and a recursive runs-dir snapshot (names and bytes, dot-entries included)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/work/handoffs/harness/evidence/WF-167/issue-161-excerpt.md",
      "requirement": "evidence for the #161 quote",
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

### 2026-12-23T18:26:45+00:00 — architecture-reviewer <!-- agent-json:6037ad10bd -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-02 (nothing from private/): the plan uses made-up fixtures only (work/handoffs/harness/WF-167-run-backfill.md:101-102). The real conversion stays a probe on the author's machine with output in private/ (work/tickets/WF-167.md:13). The default `--runs-dir private/runs` is consistent with NFR-EXP-01. At diff review, check that no fixture names or quotes the real experiments/ content.",
    "R-01 (layer imports, ADR-0005) does not reach this change. ADR-0005 scopes the layers to `template/.harness/bin/` (docs/adr/0005-harness-modules-in-three-layers.md:8,31), and ADR-0006 to that tree (docs/adr/0006-code-tree-mirrors-the-layers.md:6). The 'declare its layer in tools/module_view.py' consequence (0005:171) applies to bin/ modules, not to repo tools/ scripts. docs/architecture-implementation.md:18 describes tools/ generically.",
    "R-03 (guard never weakened silently): the change touches no Tier B path, scope rule or hook (plan line 72)."
  ],
  "findings": [
    {
      "dimension": "single-responsibility",
      "evidence": "The plan gives `meta.json` a second writer. `meta(...)` in tools/run_backfill.py re-states the 16-key record schema that tools/run_capture.py:264-267 builds in `write_record`. The `SAFE_NAME` regex is copied from tools/run_capture.py:20 (plan line 22). The 'one writer' rule from #161 (evidence/WF-167/issue-161-excerpt.md:3) covers the feedback writer, and the plan respects it there. The record's identity schema, though, will now be defined in two places, and nothing ties them together. If a WF-170-style key is added to run_capture later, backfilled records will silently lack it. The convention that tools/ siblings do not import each other is intentional, so this is drift risk and not a broken rule.",
      "location": "work/handoffs/harness/WF-167-run-backfill.md:31",
      "remediation": "Keep the module standalone, but make the shared schema something a test checks. In the AC-01/AC-02 tests, compare the key set of a backfilled meta.json with the keys run_capture writes, for example by running run_capture's documented output or a fixture record and comparing key sets. That way a schema change in one tool fails the other's tests. Another option is to record in the Consumer Summary that run_capture.write_record owns the key list and run_backfill mirrors it.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Dependency on issue #161: the ticket says backfill 'must wait for the Home Repo repository-grouped storage ... to be implemented and verified' (work/tickets/WF-167.md:19), and #161 names the layout `private/runs/<repository-key>/<run-name>/` (issue-161-excerpt.md:5). The plan writes `<runs-dir>/<name>` with `repository_key` null, relying on the human's dependency-gate answer A (plan line 9). That is a recorded human decision, so I do not raise it as a finding. Still unspecified: which `<repository-key>` subfolder a caller should pass as `--runs-dir` for backfilled records whose key is null. Worth a line in the Consumer Summary.",
    "Rename phase (plan lines 36-37, 69-70): free targets are checked before `mkdtemp`, and `os.rename` happens later. On POSIX, `os.rename` onto an existing empty directory replaces it silently. Onto a non-empty one it raises OSError, not `Refused`. A concurrent run_capture that has just created the same base folder could therefore be overwritten or produce a half-imported log. This is a narrow race, related to the accepted crash risk. A structural fix would be to re-check each target right before its rename and map OSError to a refusal that names the records already placed.",
    "Staging-folder visibility: the plan argues that `.run_backfill-*` is invisible to `run_capture.already_captured` because that function globs one level (tools/run_capture.py:211), which is correct. I did not check other present or future readers of runs-dir that enumerate `*` (pathlib matches dot-entries), such as a records listing. Such a reader would see a stage left by a crash as a folder.",
    "Empty-text guard: the plan's `if text:` check (plan line 53) is weaker than the writer's `text.strip()` refusal (tools/run_feedback.py:184). A log paragraph or feedback body made only of whitespace-bearing lines could reach the writer and fail as exit 2 where AC-07 expects exit 0. This is behavioural, so it is for the tdd-reviewer, not structural.",
    "No allowed_paths was handed in at invocation. I used the ticket's `allowed_paths` (work/tickets/WF-167.md:10) and checked them against the plan's touched files (plan lines 59-60): all are inside it.",
    "No import-direction linter covers tools/ (module_view checks only template/.harness/bin). The claim that the new tool imports nothing from its siblings and drives run_feedback.py only as a subprocess is checkable only at diff review."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-23T18:38:04+00:00 — tdd-reviewer <!-- agent-json:a377fa833d -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Under-specified reason check (advisory, not a defect that costs a GREEN attempt): `assertIn(reason.lower(), done.stderr.decode().lower())` searches the whole stderr line, including the `run_backfill: <absolute path>: ` prefix. The 'date', 'project' and 'already' reasons can then match text in the scratch path (for example a TMPDIR or mkdtemp suffix that contains 'date'), and a wrong reason would pass. Search only the part after the prefix: `done.stderr[len(prefix):]`.",
      "suggested_name": "test_each_input_is_refused_with_its_reason_and_writes_nothing (assert on stderr[len(prefix):])",
      "target": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/tests/test_run_backfill_ac05.py:31"
    },
    {
      "blocking": false,
      "missing": "Under-specified (advisory): AC-04 says stderr holds the missing path 'as given on the command line'. `assertIn(b\"src/gone.png\", stderr)` also passes when the tool prints the resolved absolute path, because `.../wf167-x/src/gone.png` contains that substring. Add `assertNotIn(str(self.tmp / gone).encode(), done.stderr)` so the 'as given' clause is pinned.",
      "suggested_name": "test_existing_image_is_copied_and_cited_and_the_missing_one_is_named (add the not-resolved assertion)",
      "target": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/tests/test_run_backfill_ac04.py:15"
    },
    {
      "blocking": false,
      "missing": "Promise coverage is partial (advisory). The rename-race test fills the target inside the patched `os.rename`, after any re-check. It therefore exercises only the OSError-to-Refused branch of the architecture promise ('each target is re-checked right before its os.rename; a taken target or an OSError there is a refusal'). Deleting the re-check keeps it green, so the re-check branch is deletion-insensitive. The test is also tied to the mechanism. It counts every `os.rename` call in the process and patches the shared `os` module. If the implementation uses `os.replace`, uses `from os import rename`, or does any other rename first (for example an atomic meta.json write in the stage), the test fails for a reason other than the behaviour. The plan pins `os.rename`, one call per record, so this is acceptable. When GREEN-ing AC-05, keep exactly one `os.rename` per record and no other rename. Optionally, add a second case that fills the target in a patched re-check helper, or before the second rename call, and expects the same refusal.",
      "suggested_name": "test_a_target_taken_before_its_recheck_is_refused_naming_the_placed_records",
      "target": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/tests/test_run_backfill_ac05.py:90-110"
    },
    {
      "blocking": false,
      "missing": "Cross-AC coupling (advisory). The AC-02 test (and AC-06 at tests/test_run_backfill_ac06.py:19-20) asserts the `liked` and `fault` tags, which belong to AC-03 and are not in AC-02's or AC-06's Then. GREEN for AC-02 must therefore build part of `STARTS`/`tag_for`, and AC-03 may already be green before its own GREEN step. ac-green does not require red first, so this costs no attempt. It does blur the per-AC trace. Paragraphs that map to `note` (no listed prefix) in the AC-02 and AC-06 fixtures would keep each file to its own AC. The AC-03 mutant (`Test ideas:` -> note) is still killed either way.",
      "suggested_name": "test_each_section_is_one_record_with_its_own_meta (use note-tagged paragraphs)",
      "target": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/tests/test_run_backfill_ac02.py:36-37"
    },
    {
      "blocking": false,
      "missing": "Narrow fixture (advisory). The 'log section with no paragraph' case uses a section whose only content is a whitespace line (`\"  \"`). That kills the `AC-07-empty-to-writer` mutant because the writer refuses whitespace text (tools/run_feedback.py:184). The literal case is not tested: a heading followed directly by the next heading, with zero lines between. Consider adding it as a second section.",
      "suggested_name": "test_a_log_section_with_no_lines_between_headings",
      "target": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/tests/test_run_backfill_ac07.py:9"
    }
  ],
  "infrastructure": [
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/tests/run_backfill_support.py. tree() uses os.walk, so dot-entries are included and a leftover .run_backfill-* stage is seen. records() lists dot-entries too, so every exit-0 test also catches a leftover stage.",
      "requirement": "scratch runs dir, subprocess bytes runner, recursive tree() snapshot with dot-entries, notes and log fixtures",
      "status": "EXISTS"
    },
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/tests/run_feedback_support.py (png, png_bad_crc, items), imported and not copied",
      "requirement": "valid PNG, bad-CRC PNG and the feedback.md item parser",
      "status": "EXISTS"
    },
    {
      "notes": "capture_keys() in run_backfill_support.py:51-72 returns the 14 keys (9 literal, 3 from skill_stamp, 2 from variant_stamp). It skips the later DictComp reassignment (tools/run_capture.py:269) because that is not an ast.Dict. 14 + {what, source} = 16, which matches expected_meta (10 IDENTITY + 6).",
      "requirement": "meta key set from run_capture.write_record (architecture promise F-1)",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "notes_for_caller": "No RED helper defect would cost a GREEN attempt. Checked against the writer: the expected item bytes match run_feedback.item_bytes. AC-01's FEEDBACK equals the section body with the blank lines at both ends removed, and keeps its inner trailing space and blank line. The AC-03 multi-line paragraph is passed through verbatim. The AC-04 cite line matches `![FB-01-1](images/FB-01-1.png)`. Fixtures express their ACs: the header date differs from the later-section date 2026-02-20, NO_DATE leaves no date in the header, and the row-6 fixture holds a different session id. Each plan mutant is killed. AC-01 notes-trimmed: NOTES ends in \\n\\n, so the byte compare fails. AC-02 sections-merged: two folders are expected. AC-03 test-idea-note: both tests catch it. AC-04 missing-aborts: exit 0 is required. AC-05 no-session-check: exit 2 and an unchanged tree are required. AC-06 no-suffix: the rename onto a non-empty folder fails, or the import is refused, and either breaks exit 0. AC-07 empty-to-writer: the writer refuses empty text, so exit 2. Negative claims are seen from outside: the tree() before/after snapshot, the rglob scan for 'Preamble', and directory listings for 'no feedback.md' and 'one image'. One AC per file and a fresh mkdtemp per test, so the tests are hermetic. The five entries above are advisory and non-blocking.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-23T19:34:03+00:00 — architecture-reviewer <!-- agent-json:175934c0e5 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-01 / ADR-0005 / ADR-0006: does not reach this change. tools/run_backfill.py imports only the stdlib (tools/run_backfill.py:21-29). It reaches the feedback writer only as a subprocess (line 30 WRITER, line 127 subprocess.run), so issue #161's 'one writer' contract holds for feedback.md. Nothing under template/.harness/bin is touched.",
    "R-02: every fixture is made up (tests/run_backfill_support.py:31-51: 'made-up-session-0001', 'demo', 'pilot', 'alpha', 'beta'). No fixture quotes experiments/ or private/ content, and the default `--runs-dir private/runs` (tools/run_backfill.py:249) writes only into the gitignored tree. Observation: run_capture.write_record redacts home-directory paths in string meta values and run.md (tools/run_capture.py:269, 274). run_backfill writes `what` (tools/run_backfill.py:89) and notes.md (line 177) verbatim. AC-01 requires the verbatim notes.md, and output stays in private/, so this is not a breach. It is a difference a consumer who exports records should know about.",
    "R-03: no Tier B path, scope rule or hook is touched. Every changed file is inside allowed_paths (tools/run_backfill.py, tests/run_backfill_support.py, tests/test_run_backfill_ac01..07.py).",
    "Plan promise F-1 (meta key set) is honoured. tests/run_backfill_support.py:57-78 reads write_record's `meta = {...}` literal with ast and expands its **skill_stamp/**variant_stamp entries. tests/test_run_backfill_ac01.py:176 and tests/test_run_backfill_ac02.py:223 assert `set(meta) == capture_keys() | {what, source}`.",
    "Plan promise (rename race) is honoured. Each target is re-checked immediately before its single os.rename (tools/run_backfill.py:184-186), and an OSError becomes a Refused (lines 187-190). Both messages name the records already placed (line 184). tests/test_run_backfill_ac05.py:405-425 exercises the OSError branch.",
    "Plan promise (byte-identical runs dir on refusal) is honoured for every pre-build refusal and for the writer refusal with an existing runs dir: the stage is removed in `finally` (tools/run_backfill.py:193), tests/test_run_backfill_ac05.py:356-403 checks this with an os.walk snapshot that includes dot-entries, and the absent one-level runs dir is not created (line 390-395). The remaining gap is the multi-level parent case in finding 1. A refusal raised mid-rename leaves the records already placed, which the plan accepts explicitly and which the refusal message names."
  ],
  "findings": [
    {
      "dimension": "configuration",
      "evidence": "build() runs `runs_dir.mkdir(parents=True, exist_ok=True)` but only records `created = not runs_dir.exists()` (line 167) for the leaf. On a writer refusal, the cleanup at line 196 removes only `runs_dir` itself with `rmdir`. Any missing parent folders created at line 168 stay on disk. For example, the default `--runs-dir private/runs` in a checkout without `private/`, followed by a bad PNG refused by run_feedback.py, leaves an empty `private/`. The plan promised that a refusal does not create an absent `--runs-dir`. tests/test_run_backfill_ac05.py:390-395 covers only the pre-build refusal with a one-level path, so this branch is not tested. All refusals raised before build() are clean.",
      "location": "tools/run_backfill.py:168",
      "remediation": "Make the cleanup cover everything this call created. Option 1: record the first missing ancestor before the mkdir and remove the created chain bottom-up with rmdir only, so no other writer's content is touched. Option 2: build the stage outside runs_dir and require the parent of runs_dir to exist. Either way, add a writer-refusal case with a two-level absent `--runs-dir`.",
      "severity": "MINOR"
    },
    {
      "dimension": "single-responsibility",
      "evidence": "`captured()` copies `run_capture.already_captured` (tools/run_capture.py:208-217) line for line: the `*/meta.json` glob, the `session_id` equality and the same swallowed exceptions. That makes the 'is this session already recorded' rule a second copy that nothing ties to the first. capture_keys() guards the meta key set, but no test guards this lookup. The issue is the same kind of drift risk as plan finding F-1, now in the duplicate-detection rule, and it is the rule that stops a backfill and a capture from recording one session twice.",
      "location": "tools/run_backfill.py:153",
      "remediation": "Keep the tool standalone, but tie the rule to its owner. Add a test that feeds one fixture runs dir to both functions and asserts they give the same answer (run_capture.already_captured loaded through importlib, as load() already does for run_backfill). Alternatively, name run_capture.already_captured as the owner in the Consumer Summary next to the meta-key note.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Issue #161 says 'No automatic classification' (work/handoffs/harness/evidence/WF-167/issue-161-excerpt.md:7), while tag_for (tools/run_backfill.py:71-72) classifies log paragraphs by prefix. The ticket keeps its separately approved tag-mapping rule against #161 (work/tickets/WF-167.md:19), and AC-03 was approved by the human. This is therefore not raised as a deviation. It should be named in the Consumer Summary so a #161 reviewer does not read it as drift.",
    "Collision policy differs from the owner tool. run_capture.record_folder suffixes a taken base folder with the session id (tools/run_capture.py:220-228). run_backfill refuses for notes (AC-05 row 6) and uses -2/-3 within one log (tools/run_backfill.py:133-139). This is approved AC behaviour, and log records have no session id to suffix with. A later capture of the same date/skill/project still finds a free name through its own suffix rule. No structural break was found.",
    "A crash (not a refusal) during build() leaves a `.run_backfill-*` dot-folder in runs_dir. run_capture.already_captured globs one level and ignores it. Other readers of runs_dir that enumerate `*` were not checked (carried over from the plan review).",
    "No import-direction linter covers tools/ (module_view checks template/.harness/bin only). The claim that nothing imports run_backfill was checked only within the diff: the tests load it through importlib (tests/run_backfill_support.py:144-151). The rest of the repository was not grepped."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-23T19:34:32+00:00 — tdd-reviewer <!-- agent-json:f2aa800b9a -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "deletion-insensitive: tests/test_run_backfill_ac05.py::Refusals::test_a_refusal_does_not_create_a_missing_runs_dir stays green without tools/run_backfill.py:194-198. That test's refusal (no session id) is raised in import_notes before build() runs, so the runs dir is never created and the cleanup branch is never reached. No other test passes an absent --runs-dir. If those lines are deleted, a refusal from the writer, or any other refusal raised inside build, leaves a newly created empty --runs-dir behind. That breaks AC-05's 'runs-dir is unchanged' Then-step and the plan's ticked promise 'also when --runs-dir did not exist (it is not created)'. The two existing cases can stay in tests/test_run_backfill_ac05.py, but the in-build refusal needs its own case.",
      "suggested_name": "test_a_writer_refusal_does_not_create_a_missing_runs_dir (notes + --img bad.png from png_bad_crc(), runs_dir=self.tmp/'absent'; assert exit 2 and self.tree(absent) is None)",
      "target": "tools/run_backfill.py::build (lines 194-198, `if created and not placed: runs_dir.rmdir()`)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_run_backfill_ac05.py::Refusals::test_a_target_taken_during_the_renames_is_refused_naming_the_placed_records stays green without tools/run_backfill.py:185-186. The injected writer fills the target inside the patched os.rename, after the re-check has run, so only the OSError branch (line 189-190) is exercised. Without the re-check, an EMPTY folder another writer creates is silently replaced, because POSIX rename over an empty directory succeeds. The plan's ticked rename-race promise covers 'a taken target', so half of it is unproven. The RED review already raised this and it was deliberately not folded, so it is left non-blocking here.",
      "suggested_name": "test_an_empty_target_created_before_the_rename_is_refused (wrap module.write_item to mkdir the second target empty after the writer runs; assert Refused naming the first placed record, and that the second target is still the empty folder)",
      "target": "tools/run_backfill.py::build (lines 185-186, `if target.exists(): raise Refused(... was taken during the import ...)`)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: test_each_input_is_refused_with_its_reason_and_writes_nothing row 6 ('already', folder holds another session) stays green without tools/run_backfill.py:216. The re-check in build at line 185 refuses instead, and its message '... (already placed: none)' also contains 'already'. The tree() check passes because the stage is removed. The visible result is the same, but the writer subprocess now runs before the refusal, and the row cannot tell the two paths apart. Fixing it is optional: assert on the reason wording 'already holds a record', or make the build re-check message avoid the word 'already'.",
      "suggested_name": "tighten row 6 reason to 'already holds a record'",
      "target": "tools/run_backfill.py::import_notes (line 216, `check_free(runs_dir, [record])`)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test covers a notes file named '<unsafe>-run-notes.md' (for example '.x-run-notes.md' or 'a b-run-notes.md'). The 'file name' row uses 'demo-notes.md', which already fails NOTES_NAME, so the safe-name half added in a39870c is never reached. The risk is low: path.name holds no '/', so no traversal is possible. This is not an AC row.",
      "suggested_name": "test_notes_file_with_an_unsafe_skill_name_is_refused",
      "target": "tools/run_backfill.py::parse_notes (line 94, `or not SAFE_NAME.fullmatch(name.group(1))`)"
    },
    {
      "blocking": false,
      "missing": "ordering is not pinned: no refusal row passes a missing --img, so moving the warning back before the checks would leave every test green. The one-line stderr assertion in Refusals.refused would catch it if a row did. Advisory.",
      "suggested_name": "add a row: 'already' refusal with --img src/gone.png, asserting exactly one stderr line",
      "target": "tools/run_backfill.py::import_notes (line 221, missing-image warning printed after all checks, a39870c)"
    },
    {
      "blocking": false,
      "missing": "AC-02 states the first-comma split rule in its Then-step, but no fixture has a ', ' inside <what>. Splitting on the last comma instead would keep tests/test_run_backfill_ac02.py green. Advisory.",
      "suggested_name": "test_heading_splits_on_the_first_comma (`## alpha, first, try (2026-03-01)` -> skill alpha, what 'first, try')",
      "target": "tools/run_backfill.py::HEADING (AC-02 Then: 'A heading splits on its first `, `')"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/run_backfill_support.py (Case, tree, backfill, run_ok)",
      "requirement": "scratch runs dir, subprocess bytes runner, tree() snapshot with dot-entries (outside observation for 'writes nothing')",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_backfill_support.py::capture_keys, asserted in tests/test_run_backfill_ac01.py:22 and tests/test_run_backfill_ac02.py:35 (diff-relative)",
      "requirement": "meta key-set pin against run_capture.write_record (architecture promise F-1)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_feedback_support.py (png, png_bad_crc, items)",
      "requirement": "PNG fixtures (valid and bad CRC) and feedback.md item parser",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": {
    "conventions": "Tests are in tests/ (collected by discover), one file per AC, and tagged @ac(WF-167:AC-0N), which matches [ac] tag. Neither AGENTS.md nor [gates] full declares a coverage floor, so none is lowered. Diff checked: /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/work/handoffs/harness/evidence/WF-167/g2-diff.patch; implementation: /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/tools/run_backfill.py",
    "per_ac_deletion": {
      "AC-01": "sensitive. Exact meta dict and key set, notes.md byte-identical to a fixture with a trailing space and a final blank line, and the exact FB-01 note text. The notes-trimmed mutant is killed.",
      "AC-02": "sensitive. Two folders, printed order, full meta for each, one item each, and no 'Preamble' bytes in any file under runs. The sections-merged mutant is killed. The first-comma split is not pinned (advisory gap above).",
      "AC-03": "sensitive. Every table row is checked through tag_for, including 'Requested' and lowercase 'liked:'. import_log is checked for order, ids and verbatim multi-line text. The test-idea-note mutant is killed.",
      "AC-04": "sensitive. Exit 0, the missing path as given (relative, and not its resolved form), the existing image copied byte for byte as the only image, and the FB-01 citation. The missing-aborts mutant is killed.",
      "AC-05": "all 10 table rows are covered (12 subtests, with project tested for both commands). 'Nothing written' is observed from outside through a recursive tree() of names and bytes, dot-entries included. The writer-refusal stage cleanup is sensitive. The no-session-check mutant is killed. Gaps: the cleanup of a runs dir this run created (blocking), and the re-check before rename (advisory).",
      "AC-06": "sensitive. Base and -2 folders, each with its own what and item. The no-suffix mutant is killed.",
      "AC-07": "sensitive. Notes with an empty and an absent section, and log sections with only whitespace and with zero lines. 'No feedback.md' is observed through the directory listing. The empty-to-writer mutant is killed."
    }
  },
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-23T19:36:05+00:00 — tdd-reviewer <!-- agent-json:91d8154eca -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [],
  "infrastructure": [
    {
      "notes": "tests/run_backfill_support.py (Case, tree, backfill, run_ok)",
      "requirement": "scratch runs dir, subprocess bytes runner, tree() snapshot with dot-entries (outside observation for 'writes nothing')",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_backfill_support.py::capture_keys; tests/test_run_backfill_ac05.py::test_the_already_captured_rule_is_run_capture_s (load_capture via importlib, never imported as a package)",
      "requirement": "meta key-set pin against run_capture.write_record, and the already-captured rule compared against run_capture.already_captured",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_feedback_support.py (png, png_bad_crc, items)",
      "requirement": "PNG fixtures (valid and bad CRC) and feedback.md item parser",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": {
    "conventions": "Tests are in tests/ (collected by discover), one file per AC, and tagged @ac(WF-167:AC-0N), which matches [ac] tag. No coverage floor is declared in AGENTS.md or [gates] full. Diff reviewed: /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/work/handoffs/harness/evidence/WF-167/g2-diff.patch; implementation: /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-167/tools/run_backfill.py",
    "minor_non_blocking_observation": "test_an_empty_target_made_before_its_rename_is_refused_naming_the_placed_records replaces module.write_item without restoring it. This is harmless because self.load() builds a fresh module per test, but a try/finally like the rename test's would make it robust to reuse.",
    "per_ac_deletion": "All seven ACs are deletion-sensitive on their Then-steps. Every negative claim is observed from outside the code under test: the recursive tree() snapshot, directory listings, the parent-existence check and stderr line counts. All plan promises are now covered by tests. The seven saved mutants are reported killed.",
    "re_review_of_prior_findings": {
      "1_runs_dir_cleanup (was blocking)": "resolved. tools/run_backfill.py:169-172 records each missing level and tools/run_backfill.py:198-202 removes them deepest first. test_a_writer_refusal_does_not_create_a_missing_runs_dir_or_its_parents reaches build through a writer refusal (bad.png) with tmp/private/runs absent, and asserts tmp/private does not exist. It is deletion-sensitive, both for the cleanup loop and for the walk up to the parents.",
      "2_recheck_before_rename": "resolved. test_an_empty_target_made_before_its_rename_is_refused_naming_the_placed_records creates the second target empty inside the stage-writing loop, after check_free. Without tools/run_backfill.py:189-190, os.rename over an empty directory succeeds, so assertRaises fails, and the test also asserts the other writer's folder was not replaced. The OSError branch is still covered by the rename-wrapper test.",
      "3_check_free_in_notes": "resolved. Rows 7 and 8 (notes) and the log 'already' row now expect 'already holds a record' (tools/run_backfill.py:150). Without check_free, the build re-check message ('was taken during the import (already placed: none)') no longer matches. Row 6 (session found in another folder) still expects 'already', which is correct for the captured() message.",
      "4_unsafe_notes_skill": "resolved. The 'a b-run-notes.md' row expects 'file name'. Without the SAFE_NAME check, the import either succeeds (exit 0) or fails in the writer with a different reason, and both fail the row.",
      "5_warning_order": "resolved. The row combining an 'already holds a record' refusal with --img src/gone.png plus refused()'s single-stderr-line assertion catches a warning printed before the checks.",
      "6_first_comma_split": "resolved. AC-02's heading '## alpha, first try, again (2026-03-01)' expects what='first try, again'. Splitting on the last comma would give skill 'alpha, first try', which changes the folder and meta, so the test fails."
    }
  },
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
### What went wrong
- `h ticket sync WF-167` (at normalize) posted the WF-167 spec as a comment on the unrelated merged PR #167, the same
  defect as WF-165 → PR #165. Root cause: `[tracker] kind = "github"` reads WF-NNN as GitHub number NNN; WF-171 (the
  fix) had not landed, and `/ticket-normalize` still tells every run to sync. Deleted on the human's answer
  (pause `1991b527d353`).
- The AC-01 `h commit` output was piped into `tail`, against the quiet-output rule. Nothing was hidden (the commit
  landed and the exit code was checked after); later commits wrote to a log and echoed the exit code.
- G2 tdd-reviewer found the cleanup of a `--runs-dir` the import created untested (blocking), and the
  architecture-reviewer found that only the leaf folder was removed. Root cause: the AC-05 promise said "it is not
  created", and the test only covered a one-level absent runs dir. Fixed in b783c2d.
### Finding files
- none: the ticket named `tools/run_capture.py`, `tools/run_feedback.py` and their test support modules.
### Missing automated checks
- `h ticket sync` still posts without checking the target is this ticket's issue (WF-171 owns it).
- Nothing checks that a test helper does not shadow a `unittest.TestCase` method (`run`); it surfaced as a confusing
  failure in RED.
### Standards
- A cleanup promise ("a refusal leaves the folder as it was") is tested with every level the code may create, not only
  the leaf.
### Expensive calls
- G0b took about 44 minutes (unittest discover 2615 s) and the full gate about 45 minutes, because the fleet slots
  share the machine. G0b ran twice (before and after the G2 fixes), the full gate once.
### Instructions that changed nothing
- none
### Missing information
- none
### Memory queue
- `ticket-id-vs-pr-number.md` (existing): a second occurrence (WF-167 → PR #167) after the memory already warned; the
  rule to skip `h ticket sync` under `/fleet` must be applied at normalize, where `/ticket-normalize` says to run it.
