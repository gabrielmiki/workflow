# WF-166: Tools: turn unused test-idea feedback into draft skill-eval cases

## Consumer Summary
`tools/run_drafts.py` (stdlib only, standalone; no `template/` change) turns the author's `test-idea` feedback items
in run records into draft skill-eval cases.

**Interface**
- `python3 tools/run_drafts.py list --skill <name> [--runs-dir private/runs]`: one line per unused `test-idea` item
  of the runs whose `meta.json` `skill` equals `<name>`: `<run>\t<FB-NN>\t<first line of the text>`. Runs sorted by
  folder name, items by number inside each run. Exit 0 (no output when nothing is unused).
- `python3 tools/run_drafts.py make --skill <name> --run <run> --item FB-NN --evals-dir <dir> [--runs-dir
  private/runs]`: writes `<evals-dir>/<run>-<FB-NN>/` and prints its path, exit 0.
- Every refusal: one line `run_drafts: <reason>` on stderr, exit 2, nothing written (not an `FB-NN` id, a run that is
  not one folder name, a run of another skill or without a readable `meta.json`, a missing evals dir, an item already
  used, absent, or not tagged `test-idea`, an existing case folder, a malformed `used.json`).

**Case folder**: `case.yaml` (`status: draft`, `skill`, `source_run`, `source_item`, values as JSON strings),
`prompt.md` (the author's messages of `run.md`, the fenced blocks before `## Files written`, joined by a blank line),
`graders/01-from-feedback.md` (the item's text, byte for byte) and an empty `files/`.

**used.json** (in the run folder): `{"FB-NN": "<case folder name>"}`, written under an exclusive `flock` on the run
folder (the same lock `run_feedback.py` takes), via `.used.json.tmp` + `os.replace`. Write order: exclusive
`mkdir` of the case folder, then the mark, then the files; a failed write removes the folder and restores
`used.json`. An item in `used.json` is never listed or drafted again, into any evals dir.

**Invariants and gotchas**
- Reads the formats of `run_feedback.py` ("Item format") and `run_capture.render_run`; a change to either breaks this.
- The run's skill comes from `meta.json`, never the folder name. Only `test-idea` items are read (pause
  `e1faf8ad25f1`); promoting a `note` is not supported.
- NFR-EXP-01: a draft is run-record content, so `--evals-dir` belongs under `private/`, like the runs dir. The script
  does not check where it writes; moving a reviewed case into a committed tree is the author's step in /skill-eval,
  where they redact it (pause `15e36fb9d2e9`).
- Follow-ups: FU-1 → comment on WF-168 (the `tools/` line of `module_view.py`); FU-2 → WF-174 (pin the hardening lines).

## Context
A new standalone script, `tools/run_drafts.py`, turns `test-idea` feedback items (WF-165 `feedback.md`) of a skill's
run records (WF-163/WF-170) into draft skill-eval cases, and marks each item used in the run's `used.json` so it is
never drafted twice (FR-EXP-04; stdlib only, NFR-EXP-02; run-record text and NFR-EXP-01: see Impact Analysis).

## Acceptance criteria (approved, pause 7adb2b620a5a; copy in work/tickets/WF-166.md)

### AC-01: The list shows only unused test ideas of the skill
Given a runs dir holding records (folders with `meta.json` and `run.md`) of the skills `architecture` and `other`,
each with `feedback.md` items tagged `test-idea`, `fault` and `liked` (written by the real `tools/run_feedback.py`),
where one `test-idea` text holds, as its second line, a line shaped like an item header, one `architecture` item is
already in its run's `used.json` (as `{"FB-0N": "<run>-FB-0N"}`), one `architecture` run has no `feedback.md`, and one `other` run's folder name contains `architecture`
When `python3 tools/run_drafts.py list --skill architecture --runs-dir <dir>` runs
Then it exits 0 with empty stderr and prints exactly one line per unused `test-idea` item of the runs whose
`meta.json` `skill` is `architecture`, as `<run folder>\t<FB-NN>\t<first line of the text>`, sorted by run folder
then item id; the run without `feedback.md` adds no line
Seam: `python3 tools/run_drafts.py list` → `run_drafts.list_unused`
Proof: pin+mutant: the filter test passes, and fails when the tag filter is removed

### AC-02: A draft case is written from one item
Given `architecture` runs `r1` and `r2`, each with a `test-idea` item `FB-02` (different texts), where `r1`'s `run.md`
is rendered by the real `run_capture.render_run` from two author messages (one holding a run of four backticks, one
holding a line `## Files written`) and one Write tool call, so `run.md` also ends with a real `## Files written` section
When `python3 tools/run_drafts.py make --skill architecture --run r1 --item FB-02 --evals-dir <evals> --runs-dir <dir>` runs
Then it exits 0 and prints the case folder `<evals>/r1-FB-02`, which holds exactly:
`case.yaml` equal to `status: draft\nskill: "architecture"\nsource_run: "r1"\nsource_item: "FB-02"\n`;
`prompt.md` equal to the two messages without their fences, joined by one blank line, ending with one newline;
`graders/01-from-feedback.md` equal to `r1`'s `FB-02` text followed by one newline; and an empty `files/` folder;
and `feedback.md` and `run.md` of `r1` are byte-identical before and after
Seam: `python3 tools/run_drafts.py make` → `run_drafts.make_case`
Proof: pin+mutant: the folder test passes, and fails when `case.yaml` is written without the `source_item` line

### AC-03: A used item is not listed or drafted again
Given `FB-02` of `r1` already drafted by `make`
When `list` runs, and then `make` runs again for `FB-02`, once with the same `--evals-dir` and once with another
Then `<runs-dir>/r1/used.json` parses as the JSON object `{"FB-02": "r1-FB-02"}`, `list` no longer shows `FB-02`,
and each second `make` exits 2 with a stderr line naming `FB-02` and the words `already used`, adding no case folder
Seam: `used.json` read by `run_drafts.list_unused` and `run_drafts.make_case`
Proof: pin+mutant: both checks pass, and fail when `used.json` is not written

### AC-04: An item that is not an unused test idea is refused
Given a run `r1` of `architecture`, and an existing empty evals dir
When `run_drafts.py make` runs with `<arguments>`
Then it exits 2 with one stderr line naming `<value>` and `<reason>`, nothing on stdout, no file or folder created
anywhere under the scratch folder (evals dir included), and `used.json` unchanged

| arguments | value | reason |
|---|---|---|
| `--item` of an item tagged `fault` | the item id | its tag `fault` |
| `--item` of an item tagged `liked` | the item id | its tag `liked` |
| `--item FB-09`, absent from the run | `FB-09` | not found |
| `--run` of a run whose `meta.json` skill is `other` | the run | its skill `other` |
| `--item` whose case folder already exists in the evals dir | the folder | already exists |
| `--item FB-02/../x` | `FB-02/../x` | not an item id (FB-NN) |
| `--run ../r1` | `../r1` | not one folder name |

Seam: the command line of `run_drafts.py`
Proof: pin+mutant: the refusal test passes, and fails when any tag is accepted (second mutant: the skill check removed,
killed by the `other` row)

### Changed after tdd-reviewer (plan, NEEDS_REVISION)
- AC-01: runs without `feedback.md`; a folder-name trap; the skill is read from `meta.json`.
- AC-02: every file given byte for byte; `run.md` from the real `render_run` with a long fence and a `## Files
  written` line in a message; a second run with the same item id; `feedback.md` and `run.md` unchanged.
- AC-03: the exact `used.json` object and the words `already used`.
- AC-04: path-shaped `--item` and `--run` rows; nothing created anywhere under the scratch folder.
- RED note: split each list line with `maxsplit=2`.
- Second pass (READY), non-blocking items folded in: the header-shaped line is the text's second line; the fixture's
  `used.json` has AC-03's shape; `r1` has a real `## Files written` section; AC-02's mutant named exactly; AC-04 starts
  from an existing evals dir and has a second mutant for the skill check. Fixture messages hold no home paths and end
  without a newline.

## allowed_paths (armed)
- `tools/run_drafts.py`: the script (the ticket's scope)
- `tests/test_run_drafts_ac*.py`: one test module per AC, as WF-163/WF-165 do
- `tests/run_drafts_support.py`: shared fixtures (a runs dir built with the real `run_capture.py` layout and the real
  `run_feedback.py` writer)

## Scope sweep
- `.harness/checklists/scope-sweep.md`: holds no items (template comment only), so no S-NN results.
- New identifiers `run_drafts`, `list_unused`, `make_case`, `used.json`: grep over `tests/ tools/ template/ docs/`, no hit.
- Consumers of contracts read (not changed): `tools/run_feedback.py` item format and `tools/run_capture.py` `run.md`/
  `meta.json`; neither is changed, so no consumer breaks.
- `tools/module_view.py --check`: it lists `tools/` as one tree entry and reads imports of `template/.harness/bin/`
  only; a new `tools/` script changes neither docs file. No hit.
- Pins on the contents of `tools/` or `tests/` (globs counting files): none found (`grep -rn glob tests/`).

## Impact Analysis
- Touches: one new script, `tools/run_drafts.py` (stdlib only, nothing imports it), and its tests
  (`tests/test_run_drafts_ac0{1..4}.py`, `tests/run_drafts_support.py`). No existing file changes.
- Reads, never writes: `<runs-dir>/<run>/meta.json` (`skill`), `run.md` (`tools/run_capture.py::render_run`),
  `feedback.md` (`tools/run_feedback.py::item_bytes`). Writes: `<run>/used.json` and `<evals-dir>/<run>-<FB-NN>/`.
- Riskiest: (1) parsing `feedback.md` and `run.md` back: a fence longer than 3 and a header- or heading-shaped line
  inside a text must stay text, as `run_feedback.py::next_id` does; (2) the path-shaped `--run`/`--item`, which name a
  folder to read and one to create; (3) the write order: the case folder is claimed with an exclusive `os.mkdir` (an
  existing folder is the AC-04 refusal, so no rename can replace it), then the `used.json` mark naming it is written,
  then the files. A crash after the mark loses at most that one draft and never duplicates it; removing the mark and
  the partial folder recovers. A failed write inside `make` takes the folder away and puts `used.json` back. No temp
  folder is left in the evals tree, which belongs to skill-eval. (4) `used.json` that is unreadable or not a JSON
  object of `FB-NN` → string: `list` and `make` refuse (exit 2) rather than treat it as empty, which would re-draft.
  `used.json` is only ever replaced with `os.replace`, so `list` may read it without the lock.
- Blast radius: the harness area's tests only (G0b runs `tests/`). No other area reads these files. The skill-eval
  side (Home Repo) is untouched; `/skill-eval` step 0 calling the script is a Home Repo change, done in its own session.
- Not in scope, noted: `docs/architecture-implementation.md` describes `tools/` as `module_view.py` only (generated from
  `tools/module_view.py` `REPO_TREE`); it is already stale for `run_capture.py`, `run_feedback.py`, `slow_tests.py`.
- Notes from the dependency gate (pause `e1faf8ad25f1`, answer A): GitHub issue #161 was OPEN when the run started
  (evidence `work/handoffs/harness/evidence/WF-166/dependency-check.txt`); its code parts landed in WF-165 and WF-170,
  and its live pilot check is not recorded here. The Home Repo writes only tag `note`; promoting a note to `test-idea`
  is an explicit decision not taken, so this script reads `test-idea` only.
- NFR-EXP-01 decision (pause `15e36fb9d2e9`, answer A): a draft case is run-record content. It belongs under a
  `private/` evals dir; moving a reviewed case into a committed tree is the author's step in `/skill-eval`, where they
  redact it. The script does not check the path; its docstring, the `--evals-dir` help and the Consumer Summary say so.
- `h ticket sync WF-166` was not run: `[tracker] kind = "github"` reads WF-166 as #166, which is the WF-165 feature
  PR, and the target check (WF-171) is not on main. `h ticket validate WF-166` exit 0 instead.
- Dependency manifest:
  | Dependency | Kind | Declared in | Present? | Action |
  |---|---|---|---|---|
  | WF-163 run_capture (`run.md`, `meta.json`) | Internal code | ticket | merged #162 | proceed |
  | WF-165 run_feedback (item format) | Internal code | ticket | merged #166 | proceed |
  | WF-170 capture identity (one repository group per `--runs-dir`) | Internal code | issue #161 | merged #168 | proceed + note |
  | GitHub issue #161 | Blocked-by link | ticket | OPEN | stub + track: human said go (e1faf8ad25f1) |
  | `note` → `test-idea` promotion | Undefined contract | ticket | no decision | stub + track: out of scope |
  | skill-eval `assets/case-template` | External (Home Repo) | ticket | outside repo | proceed + note |

## Plan
Structural: a new module (architecture-reviewer at plan). Every file is inside `allowed_paths`.

`tools/run_drafts.py`, shape: `Refused(Exception)`; `ITEM_ID = re.compile(r"FB-\d{2,}")`; `read_items(data: bytes)
-> list[(id, tag, text)]` (fence-aware, header `## FB-NN · <tag> · <date>`, image lines skipped);
`skill_runs(runs_dir, skill)` (folders with `meta.json` whose `skill` equals it, sorted); `load_used(folder) -> dict`;
`list_unused(runs_dir, skill) -> list[(run, id, first line)]`; `author_messages(run_md: str) -> list[str]` (fenced
blocks before the first `## Files written` outside a fence); `make_case(runs_dir, skill, run, item_id, evals_dir) ->
Path` under `fcntl.flock(LOCK_EX)` on the run folder (as `run_feedback.py::save`), all checks before any write, then
`os.mkdir(case)` (exclusive claim), the `used.json` mark (temp file + `os.replace`), then the case files, with a
rollback of both on a failed write; the docstring cites `run_feedback.py`'s "Item format" and
`run_capture.render_run` as the contracts it reads; `main`
with subcommands `list` and `make`, `--runs-dir` default `private/runs`, every refusal `run_drafts: <line>` on stderr,
exit 2. Tests drive it as a subprocess; `tests/run_drafts_support.py` builds records with `render_run` (loaded by
`importlib` from `tools/run_capture.py`) and items with the real `tools/run_feedback.py` subprocess.

### AC-01
- [x] support: `Case` with `make_record(name, skill, messages, writes=())` and `add_item(run, tag, text)`.
- [x] test `tests/test_run_drafts_ac01.py`: the Given of AC-01; the exact printed lines (split with `maxsplit=2`).
- [x] code: `read_items`, `skill_runs`, `load_used`, `list_unused`, the `list` subcommand.
- [x] mutant `work/handoffs/harness/mutants/WF-166-AC-01-no-tag-filter.diff`: in `list_unused`, the line
  `if tag == "test-idea" and item_id not in used:` becomes `if item_id not in used:`.

### AC-02
- [x] test `tests/test_run_drafts_ac02.py`: exact bytes of `case.yaml`, `prompt.md`, the grader; empty `files/`; `r2`'s
  same id not used; `feedback.md`, `run.md` unchanged; stdout is the case folder.
- [x] code: `author_messages`, `make_case` (happy path), the `make` subcommand.
- [x] docstring and `--evals-dir` help state the NFR-EXP-01 rule (c8a0432) (pause `15e36fb9d2e9`); Consumer Summary written at close.
- [x] mutant `WF-166-AC-02-no-source-item.diff`: in `make_case`, the `source_item` line of `case.yaml` is dropped.

### AC-03
- [x] test `tests/test_run_drafts_ac03.py`: `used.json` equals `{"FB-02": "r1-FB-02"}`; `list` no longer shows it;
  second `make` into the same and into another evals dir exits 2 with `FB-02` and `already used`, no new folder.
- [x] code: `used.json` written in `make_case` after the exclusive `os.mkdir` claim and before the files; the used check
  first among the item checks; an unreadable or malformed `used.json` refused (exit 2) by `load_used`.
- [x] code: a `FileExistsError` from the claiming `os.mkdir` (a racing creator) is the same "already exists" refusal,
  exit 2; the `used.json` temp file has a fixed name (`.used.json.tmp`), removed under the lock at the next `make`.
- [x] mutant `WF-166-AC-03-no-used-json.diff`: the `os.replace(...)` that writes `used.json` (and its temp write)
  removed.

### AC-04
- [x] test `tests/test_run_drafts_ac04.py`: one subTest per Examples row; the scratch tree snapshotted (paths and bytes)
  before and after; the evals dir exists before every row.
- [x] code: refusals for a non-`FB-NN` item, a run name that is not one folder name, a run of another skill, an absent
  item, a non-`test-idea` tag, an existing case folder.
- [x] mutant `WF-166-AC-04-any-tag.diff`: the tag check `if tag != "test-idea": raise Refused(...)` removed.
- [x] mutant `WF-166-AC-04-no-skill-check.diff`: the skill check in `make_case` removed.

## Gates
- G0: `h trace WF-166` exit 0, ok true (AC-01..AC-04 green).
- G0-scope: `h scopecheck WF-166` exit 0, no violations (6 files, all in allowed_paths).
- G0b: `h gate g0b WF-166` exit 0: `tests` 792 tests OK (34 skipped), `h selftest` 471 tests OK.
- G1: N/A (not configured). Every AC is pin+mutant; the five mutants in `work/handoffs/harness/mutants/` each print
  `"result": "killed"` from `h mutant` (AC-01 no-tag-filter, AC-02 no-source-item, AC-03 no-used-json, AC-04 any-tag,
  AC-04 no-skill-check).
- G2 reviewers: tdd-reviewer final READY (deletion question answered yes for every AC-bearing line; five non-blocking
  gaps, FU-2); architecture-reviewer APPROVE, no findings (write order matches the plan; R-01/R-02/R-03 hold).
  security-reviewer not run: the diff touches no auth, crypto, tenancy, secrets or infrastructure, and `[gates]
  security` is not configured (`h gate security WF-166`: no scanner configured). `h verdict require WF-166
  tdd-reviewer architecture-reviewer --phase g2` exit 0.

## Progress
- [x] /ticket-load → branch `feat/WF-166-run-drafts` from `origin/main` 16ae66e; dependency gate `e1faf8ad25f1`
  answered "A: go now, reading test-idea only".
- [x] /ticket-normalize → tdd-reviewer NEEDS_REVISION then READY; ACs approved (pause `7adb2b620a5a`, A); ticket
  updated (ACs, `traces_to` + NFR-EXP-01), `h ticket validate` exit 0; guard armed (`h state init`, 4 ACs pin+mutant).
- [x] Plan → architecture-reviewer REVISE then APPROVE; NFR-EXP-01 decision (pause `15e36fb9d2e9`, A).
- [x] C1 checkpoint.
- [x] RED → `h trace WF-166 --expect red` exit 0 (log `evidence/WF-166/red-trace.log`); tdd-reviewer RED READY.
- [x] GREEN → 058c781 (AC-01 list), c8a0432 (AC-02 make), 27977d9 (AC-03 used.json), d148450 (AC-04 refusals),
  8331297 (review fix: run.md bytes not UTF-8 kept via surrogateescape). Each AC green on its first `h commit` attempt.
- [x] Mutants: five diffs in `work/handoffs/harness/mutants/`, each `"result": "killed"`.
- [x] Gates: G0, G0-scope, G0b green; G1 N/A (not configured); G2 reviewers READY/APPROVE; `h gate full WF-166`
  exit 0 (log `evidence/WF-166/gate-full.txt`).
- [x] C3 checkpoint.
- [x] /ticket-close → Consumer Summary, Post-mortem; routing `5c2ed48a7bdb` (A: FU-1 comment on WF-168, FU-2 → WF-174); scopecheck exit 0; base = origin/main 16ae66e (no rebase needed); `h audit` exit 0; PR #172 opened; status in_review.
- [x] /ticket-pr-review → codex lenses review 6486418408 on 8331297 (pause `11ca3a65d726`, A: CODEX_HOME read-only copy): 1 finding, F-01 test-coverage major (rollback unpinned) → fixed a565114 (test in `test_run_drafts_ac03.py`, mutant `WF-166-AC-03-no-rollback.diff` killed); `h review final` head a565114; WF-174 AC-01 (rollback) dropped as covered.

## Current state
- Done: PR #172 merged as 67b25e9; `h review finalize` set `done` and released the guard; merge pause resolved `merged`.
- Remaining: the chore PR with this handoff, the ticket, WF-174, the WF-168 comment, evidence, mutants and signals.

## Do-NOT-redo
- `h ticket sync WF-166`: posts to PR #166 (unrelated); use `h ticket validate WF-166`.
- RED, GREEN, mutants, G0–G2: all green on HEAD 8331297; re-run only after a code change.

## Next steps
1. Chore PR `chore(WF-166): harness signals` from a fresh main; then nothing.

## Resume with
- `/ticket-run WF-166`

## Environment & constraints
- Test: `cd tests && PYTHONPATH="$PWD/../bin" python3 -m unittest -q test_run_drafts_ac01` · stdlib only.
- Evidence: `work/handoffs/harness/evidence/WF-166/dependency-check.txt` (issue #161 state, dependency merges).

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | architecture-reviewer (plan): `tools/module_view.py` `REPO_TREE` describes `tools/` as `module_view.py` only; stale for `run_capture.py`, `run_feedback.py`, `slow_tests.py`, `run_drafts.py` | comment_on WF-168 (pause `5c2ed48a7bdb`, A; `work/tickets/comments/WF-168.md`) | WF-168 |
| FU-2 | tdd-reviewer (G2, non-blocking): hardening lines of `tools/run_drafts.py` no AC pins (the rollback was later pinned by review F-01, a565114): the image-line skip in `read_items` (reachable: `run_feedback.py --img`), the fence-outside-an-item skip, the `## Files written` stop, the per-run id sort, and the refusals for no runs dir, a malformed `used.json`, a run without `meta.json`, a missing evals dir, plus a leftover `.used.json.tmp` | new_ticket (pause `5c2ed48a7bdb`, A; id from the lead) | WF-174 |

## Agent Outputs
<!-- appended by the SubagentStop hook -->

### 2026-12-23T18:19:56+00:00 — tdd-reviewer <!-- agent-json:03b97a68db -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The Given has no `architecture` run that lacks feedback.md (a run captured with no feedback yet). That is the most common real record, and nothing pins what `list` does with it: skip it silently, or crash.",
        "The AC does not say where a run's skill comes from (meta.json `skill` or the folder name `<date>-<skill>-<project>`). With the fixture as drafted, both sources give the same answer, so a filter that reads the folder name would pass.",
        "The output has three tab-separated fields and the last one is free text. The test must split with maxsplit=2, or a tab in the text breaks the parse (this will be checked again at RED)."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add to the Given: (a) an `architecture` run with meta.json and run.md but no feedback.md, which adds no line, exits 0 and leaves stderr empty; (b) an `other` run whose folder name contains `architecture` (meta.json `skill: other`), which is not listed. State in the Then that the skill is read from meta.json `skill`.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "prompt.md is not given byte for byte. 'holding the author's messages of run.md (its fenced blocks, in order ...)' leaves three things open: whether the fences are kept or stripped, what separates two messages, and whether there is a trailing newline. 'Holding' also reads as a substring check. Two correct implementations would produce different files, so the assertion is not binary.",
        "The fixture does not test the run.md parse. run.md should be rendered by the real `run_capture.render_run` (tools/run_capture.py:128), with one message that contains a run of backticks (so the fence is longer than 3) and one that contains a line `## Files written`. Otherwise a naive split on '```' or on that line passes.",
        "No other run has an item with the same id. If a second `architecture` run also has an `FB-02` with different text, the test proves the item comes from `--run r1` and not from the first FB-02 found.",
        "The ticket says feedback.md is never rewritten (ticket line 13; Scope Out lists 'changing feedback.md'), but no Then-step observes it."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Give prompt.md exactly, for example: 'prompt.md is the author's messages without their fences, joined by one blank line, ending with one newline' (or whatever form is chosen), and assert equality, not containment. Build run.md with run_capture.render_run from messages that include a backtick run and a `## Files written` line. Add a second architecture run `r2` that also has an FB-02. Add to the Then: 'feedback.md and run.md of r1 are byte-identical before and after'.",
      "testable": false
    },
    {
      "ac": "AC-03",
      "issues": [
        "The order of the refusals is fixed implicitly. In the same evals dir, the second `make` meets both 'already used' (AC-03) and 'case folder exists' (AC-04 row 5). The AC requires the 'already used' message, so the used check must come first. That is fine, but the test must assert the exact reason. If the test checks only exit 2, the mutant survives the same-evals-dir check, because the existing-folder refusal also exits 2. The other-evals-dir make and the used.json assertion still kill it, so the route holds."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Assert that the stderr of each second make names FB-02 and the words 'already used'. Assert that used.json parses as a JSON object equal to {\"FB-02\": \"r1-FB-02\"}.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "The case folder name is built from `--run` and `--item` (`<evals>/<run>-<item>`), and no row refuses a path-shaped value. With `--item 'FB-02/../../x'` or `--run ../r1`, the script could write outside the evals dir or read outside the runs dir (run_feedback.py:187 refuses this for --run; the new script has no stated rule).",
        "The named mutant ('any tag accepted') reaches only the `fault` and `liked` rows. The not-found, skill-mismatch and existing-folder rows stay green under it. The route is still plausible for the AC as declared, but the skill-mismatch guard has no mutant of its own."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add Examples rows: `--item FB-02/../x` with reason 'not an item id (FB-NN)', and `--run ../r1` with reason 'not one folder name'. Each exits 2, writes nothing anywhere under the scratch dir and leaves used.json unchanged. Optionally save a second mutant for AC-04 that removes the skill check, killed by the skill-mismatch row.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "exact expected bytes of prompt.md, and a fixture rendered by the real run_capture.render_run with a long-fence message and a '## Files written' line inside a message",
      "suggested_name": "test_make_writes_prompt_md_from_run_md_author_messages_exactly",
      "target": "tools/run_drafts.py::make_case (prompt.md content)"
    },
    {
      "blocking": false,
      "missing": "a run of the skill without feedback.md; a run whose folder name holds the skill but whose meta.json skill differs",
      "suggested_name": "test_list_skips_runs_without_feedback_and_reads_skill_from_meta_json",
      "target": "tools/run_drafts.py::list_unused"
    },
    {
      "blocking": false,
      "missing": "feedback.md and run.md unchanged after make (the ticket's 'never rewritten'); the item comes from --run when another run has the same FB id",
      "suggested_name": "test_make_leaves_feedback_md_unchanged_and_reads_the_named_run",
      "target": "tools/run_drafts.py::make_case"
    },
    {
      "blocking": false,
      "missing": "refusal of a path-shaped --item or --run, with nothing written outside the evals dir",
      "suggested_name": "test_make_refuses_path_shaped_item_and_run",
      "target": "tools/run_drafts.py command line (make)"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned and inside the draft allowed_paths. It is new in this ticket's RED, not a blocker for the plan. Model it on tests/run_feedback_support.py (its meta.json holds `skill: made-up`; the new one needs a per-record skill).",
      "requirement": "tests/run_drafts_support.py: a runs dir whose records have meta.json with `skill`, run.md rendered by the real tools/run_capture.py render_run, and feedback items written by running the real tools/run_feedback.py as a subprocess",
      "status": "MISSING"
    },
    {
      "notes": "Saved under work/handoffs/harness/mutants/WF-166-<AC>-<name>.diff. h mutant runs the test file through [ac] run, and the plan has one test module per AC, so the per-AC runs stay separate.",
      "requirement": "saved mutant diffs for h mutant",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-166/dependency-check.txt is present. Scope sweep: .harness/checklists/scope-sweep.md has no items, and the handoff records this.",
      "requirement": "evidence cited by the plan",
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

### 2026-12-23T18:21:16+00:00 — tdd-reviewer <!-- agent-json:4a6e7292fb -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "Non-blocking: the header-shaped line has to be a later line of the test-idea text, not its first line. Otherwise 'first line of the text' and 'one line per item' cannot catch a parser that reads it as a new item.",
        "Non-blocking: the already-used item's used.json comes from the fixture. It should use the exact shape AC-03 fixes, {\"FB-NN\": \"<run>-FB-NN\"}, so AC-01 and AC-03 agree on one format."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "In the Given, write: 'the header-shaped line is the second line of the text'. The fixture's used.json is {\"FB-0N\": \"<run>-FB-0N\"}.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "The mutant 'the item id is not recorded' can be read two ways. If it means 'source_item missing from case.yaml', the exact-equality check on case.yaml kills it. If it means 'not written to used.json', nothing in AC-02's Then observes it and the mutant survives (that is AC-03's mutant).",
        "Non-blocking: the r1 fixture has no Write tool_use, so render_run emits no real '## Files written' section. A parser that copies the real section into prompt.md would still pass. Adding one Write tool_use to r1's transcript makes the real section present, and prompt.md must leave it out.",
        "Non-blocking: the fixture messages must not contain /Users/ or /home/ paths, and must not end with a newline, so that the expected prompt.md bytes are unambiguous."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Name the mutant as 'case.yaml is written without the source_item line'. Add to r1's fixture transcript one assistant Write tool_use, so run.md carries a real '## Files written' section that prompt.md excludes.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "Non-blocking: the named mutant ('any tag accepted') reaches only the fault and liked rows. The other five rows are killed only by their reason text, and none of their guards has its own mutant.",
        "Non-blocking: 'nothing created anywhere under the scratch folder' needs a fixed starting state. Either the evals dir exists before every row, or the AC says that make creating it counts as a violation."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Optional: save a second AC-04 mutant that removes the skill check, killed by the skill-other row. In the test, snapshot the whole scratch tree before and after each row. Create the evals dir before every row.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "a run.md that has a real '## Files written' section (render_run with a Write tool_use), which prompt.md must exclude",
      "suggested_name": "test_make_prompt_md_excludes_the_files_written_section",
      "target": "tools/run_drafts.py::make_case (prompt.md parse of run.md)"
    },
    {
      "blocking": false,
      "missing": "a dedicated mutant for the skill-mismatch guard",
      "suggested_name": "test_make_refuses_a_run_of_another_skill",
      "target": "tools/run_drafts.py command line (make, skill guard)"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned inside the draft allowed_paths and built at RED. Its base exists in tests/run_feedback_support.py, which writes a single fixed skill and needs a per-record skill. tools/run_capture.py:128 render_run and tools/run_feedback.py:87 item_bytes are the contracts it must use.",
      "requirement": "tests/run_drafts_support.py: runs dir with per-record meta.json skill, run.md from the real run_capture.render_run, feedback items written by the real tools/run_feedback.py subprocess",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Saved as work/handoffs/harness/mutants/WF-166-<AC>-<name>.diff at RED/GREEN.",
      "requirement": "saved mutant diffs for h mutant (one test module per AC, so [ac] run stays per-AC)",
      "status": "EXISTS"
    },
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-166/work/handoffs/harness/evidence/WF-166/dependency-check.txt is present. /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-166/.harness/checklists/scope-sweep.md holds no S-NN items, and the handoff records that.",
      "requirement": "evidence cited by the plan; scope-sweep results",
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

### 2026-12-23T18:27:07+00:00 — architecture-reviewer <!-- agent-json:f8cfc04cad -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-02 / NFR-EXP-01: the planned tests build records from made-up messages, the real run_capture.render_run and the real run_feedback.py writer in a scratch folder. Nothing from private/ is read or committed here. The fixture rule 'no home paths' (handoff:75-76) keeps the expected bytes machine-independent. The open point is the runtime destination of the copied text: see the MAJOR finding.",
    "R-01 / ADR-0005 / ADR-0006: not reached. The layer rule and the code-tree layout cover template/.harness/bin only (tools/module_view.py:37). tools/run_drafts.py is a standalone script in this repository's own tools/, like run_capture.py, run_feedback.py and slow_tests.py, and nothing imports it. Placing it there fits both ADRs.",
    "R-03: not reached. No hook, Tier B rule or scope rule changes."
  ],
  "findings": [
    {
      "dimension": "requirements-traceability",
      "evidence": "The plan's `make` copies run-record content out of the runs dir. prompt.md takes the author's messages from run.md, and graders/01-from-feedback.md takes the feedback text byte for byte. run_feedback.py does not redact that text (tools/run_feedback.py:87-92); run_capture redacts only home paths in run.md (tools/run_capture.py:274). The copies go into an arbitrary --evals-dir, which the ticket says is the Home Repo's skill-eval case tree (work/tickets/WF-166.md:13). NFR-EXP-01 (work/prd/exp-experiment-loop.md:32) says 'Nothing from a run record is committed: records ... stay in private/'. The plan traces the component only to FR-EXP-04 and NFR-EXP-02. Its Impact Analysis says 'No other area reads these files' (handoff:102). It never says whether a draft case is a run record under NFR-EXP-01, or where the evals dir must live.",
      "location": "work/handoffs/harness/WF-166-run-drafts.md:97",
      "remediation": "In the Impact Analysis, map the component to NFR-EXP-01 and record a decision. One option: drafts land only under a private/ evals dir, and the script and its docstring say so. The other: FR-EXP-04 explicitly allows exporting the item and message text into committed cases, with the redaction step stated. If neither has been decided, ask the human through `h review arbitrate` before GREEN. This repository's code needs no change for either answer, but the plan must name which one holds.",
      "severity": "MAJOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "Riskiest item (3) says a crash between renaming the case folder and the os.replace of used.json is recovered because 'the next make refuses on the existing folder (AC-04 row 5)'. That holds only for the same --evals-dir. AC-03 itself runs make against another evals dir. After such a crash, `list` still shows the item and a make into another evals dir writes a second draft. That breaks the 'never drafted twice' property the plan claims (handoff:8-9).",
      "location": "work/handoffs/harness/WF-166-run-drafts.md:100",
      "remediation": "Choose the write order on purpose and correct the claim. Option one: write the used.json mark (naming the case) before renaming the case into place. A crash then loses at most one draft, never duplicates it, and can be recovered by removing the mark. Option two: keep the current order and state plainly that a crash can leave a still-listed item that can be drafted again elsewhere.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "The case is built in a hidden temp folder inside the evals dir, then renamed. (a) A crash leaves a hidden folder in the evals dir. That tree belongs to another tool (skill-eval, Home Repo), which may pick it up or commit it. (b) On POSIX, rename(2) onto an existing empty directory replaces it silently. The 'already exists' check runs earlier, and the run-folder flock does not exclude writers to the evals dir, so another process could create the target in between and the rename would replace it without a refusal.",
      "location": "work/handoffs/harness/WF-166-run-drafts.md:131",
      "remediation": "Give the temp folder a fixed, recognisable name pattern, and remove leftovers of that pattern when the next make starts under the lock, as run_feedback.py::remove_orphans does for images. Make the existence check and the final placement one atomic step. Either claim the target name exclusively at placement time, or re-check right before the rename and refuse.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Coupling to the sibling formats (judged acceptable, no finding): read_items re-implements the fence-aware header scan of tools/run_feedback.py:73-84 (HEADER at :38), and the run.md parse mirrors tools/run_capture.py:121-134. The siblings are scripts run by path, not a package. Importing them at runtime would couple three standalone tools for one regex and one loop. Re-parsing is structurally sound because the tests produce the fixtures with the real writers (render_run, the run_feedback.py subprocess), so a format change fails the tests. One weakness remains: the grammar has no single owner. run_drafts.py's docstring should cite run_feedback.py's 'Item format' docstring and run_capture.render_run as the contracts it reads.",
    "Locking: make_case takes the same exclusive flock on the run folder as run_feedback.py::save (tools/run_feedback.py:220-222), so a draft and a feedback append on one run are serialized. `list` reads used.json without the lock. That is safe only because used.json is always replaced with os.replace, never written in place, and that should stay a stated rule.",
    "load_used has no stated behaviour for an unreadable or malformed used.json, or one that is not a JSON object. Treating it as empty would re-list and re-draft used items. Refusing with exit 2 keeps the 'never twice' property. The plan should choose one; no AC pins it.",
    "Drift, not in scope: REPO_TREE describes tools/ as module_view.py only (tools/module_view.py:50-51), and that text is rendered into docs/architecture-implementation.md. It is already stale for run_capture.py, run_feedback.py and slow_tests.py, and this ticket adds one more script. The plan notes this (handoff:104-105) but leaves the Follow-ups table empty (handoff:187-188). Record it as a follow-up.",
    "The handoff's Context line attributes 'never drafted twice' to NFR-EXP-02 (handoff:9). NFR-EXP-02 is the stdlib-only rule (work/prd/exp-experiment-loop.md:34). The 'used once' property traces to FR-EXP-04 ('has not been used').",
    "Scope check: allowed_paths was taken from the ticket front matter (work/tickets/WF-166.md:10), not passed at invocation. Every planned file is inside it (handoff:94-95, 136-162)."
  ],
  "verdict": "REVISE"
}
```

### 2026-12-23T18:30:52+00:00 — architecture-reviewer <!-- agent-json:21ff25610f -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "NFR-EXP-01 (work/prd/exp-experiment-loop.md:32): resolved at plan level. A draft case counts as run-record content and belongs under a private/ evals dir. Redacting it and moving it into a committed tree is the author's step in /skill-eval. The script does not check the path, and its docstring, the --evals-dir help and the Consumer Summary say so (handoff:115-117, plan item handoff:157). That matches the remediation I offered (option one). The tests still use made-up messages written by the real render_run and run_feedback.py, so nothing from private/ is read or committed.",
    "R-01 / ADR-0005 / ADR-0006: still not reached. tools/run_drafts.py is a standalone script in tools/, nothing imports it, and the layer rule covers template/.harness/bin only."
  ],
  "findings": [
    {
      "dimension": "requirements-traceability",
      "evidence": "The handoff now maps the component to NFR-EXP-01 and records the human's decision (work/handoffs/harness/WF-166-run-drafts.md:115-117, pause 15e36fb9d2e9). The ticket's front matter still has `traces_to = [\"FR-EXP-04\", \"NFR-EXP-02\"]`. So the requirement that limits where drafts may go is in the handoff only, not in the ticket's trace record.",
      "location": "work/tickets/WF-166.md:6",
      "remediation": "Add NFR-EXP-01 to the ticket's traces_to, or have the Consumer Summary at close state the NFR-EXP-01 link so the trace survives past the handoff.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Previous MAJOR (NFR-EXP-01 unmapped): resolved, see compliance.",
    "Previous MINOR (write order): resolved. The order is now exclusive os.mkdir claim, then the used.json mark (temp file + os.replace), then the case files (handoff:100-103, 138-140). The crash claim is now correct: a crash loses at most one draft and never duplicates it, including into another --evals-dir.",
    "Previous MINOR (temp folder in the evals tree, rename over an empty dir): resolved. There is no temp folder in the evals tree, and os.mkdir is the atomic claim, so no rename can replace an existing target (handoff:100-104). GREEN should map a FileExistsError from that os.mkdir (a racing creator after the pre-check) to the same 'already exists' refusal with exit 2. Otherwise the race surfaces as a traceback. No AC pins this.",
    "Previous uncertain items, all resolved: load_used refuses a malformed or non-object used.json with exit 2 (handoff:104-105, 164); 'used.json only replaced with os.replace' is a stated rule (handoff:105-106); the docstring cites run_feedback.py's 'Item format' and run_capture.render_run as contracts (handoff:140-141); the Context line no longer credits 'never twice' to NFR-EXP-02 (handoff:7-9); the REPO_TREE drift is FU-1 (handoff:201).",
    "Rollback leftovers: a crash between the temp write and the os.replace of used.json can leave a temp file in the run folder (not the evals tree). That is harmless, but GREEN could give it a fixed name pattern so the next make, under the lock, can remove it, as run_feedback.py::remove_orphans does. Not a finding.",
    "AC-04 'nothing created anywhere': the lock is a flock on the run folder's directory fd, as in tools/run_feedback.py:220-222, so it creates no lock file, and all checks run before any write (handoff:139). This is consistent.",
    "Scope check: allowed_paths was taken from the ticket front matter (work/tickets/WF-166.md:10), not passed at invocation. Every planned file is inside it."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-23T18:35:31+00:00 — tdd-reviewer <!-- agent-json:9d799da9cd -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Not a helper defect, just a wording risk for GREEN: the approved table writes the reason as `its tag \\`fault\\`` / `its tag \\`liked\\`` / `its skill \\`other\\``, with backticks. The test asserts the plain substrings 'its tag fault', 'its tag liked' and 'its skill other'. If the GREEN code copies the Gherkin and keeps the backticks, these rows fail. The stderr text must be written without backticks around the value.",
      "suggested_name": "test_each_refusal_exits_2_with_one_line_and_writes_nothing",
      "target": "tests/test_run_drafts_ac04.py:24-25"
    },
    {
      "blocking": false,
      "missing": "Not a defect, a constraint for GREEN: self.tree() snapshots the whole scratch folder, including runs/<run>/. So a lock file, temp file or used.json rewrite left behind on a refusal path fails the test. That matches the Gherkin ('no file or folder created anywhere', 'used.json unchanged'). If make_case takes a lock, it should flock the run folder's fd the way run_feedback.py does, not create a lock file.",
      "suggested_name": "n/a",
      "target": "tests/test_run_drafts_ac04.py:46, tests/test_run_drafts_ac03.py:36"
    },
    {
      "blocking": false,
      "missing": "Not a defect, an ordering constraint the Gherkin implies: on the second make with the same --evals-dir, the case folder r1-FB-02 already exists, but the test expects 'already used'. So make_case must check used.json before it checks whether the case folder exists. AC-04's 'already exists' row uses the unused FB-02, so the two checks never conflict.",
      "suggested_name": "n/a",
      "target": "tests/test_run_drafts_ac03.py:27-35"
    },
    {
      "blocking": false,
      "missing": "Minor hermeticity point, not blocking: the existing r1-FB-02 folder is removed only at the end of a passing subTest. If the 'already exists' row fails, the folder stays for the next two rows. Those rows compare the tree against a snapshot taken per row, so they are not affected. But if a wrong implementation creates r1-FB-02 in an earlier row, existing.mkdir() raises FileExistsError and the row errors instead of failing on its assertion. That only happens with a wrong implementation, so it costs no GREEN attempt when GREEN is correct.",
      "suggested_name": "n/a",
      "target": "tests/test_run_drafts_ac04.py:34-48"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/run_drafts_support.py:62-76. The project path resolves under /private/var (tmp is .resolve()d), so render_run's relative_to(project) gives 'out/design.md', as the precondition at tests/test_run_drafts_ac02.py:25 expects. The tag 'note' used in AC-02's setUp is in run_feedback.TAGS (tools/run_feedback.py:36). The --json receipt key 'item_id' matches tools/run_feedback.py:268.",
      "requirement": "scratch run records written by the real producers (run_capture.render_run, run_feedback.py as a subprocess)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_drafts_support.py:78-88. Because cwd is the scratch folder, relative-path writes also land inside the tree() snapshot.",
      "requirement": "bytes-I/O subprocess runner, run from inside the scratch folder",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_drafts_support.py:96-100. It maps each path to its bytes (rglob includes dotfiles), so files that were added, removed or changed are all seen from outside run_drafts.py.",
      "requirement": "whole-scratch snapshot for negative claims",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "notes": "I checked every RED helper-defect class and found none. (1) Parsing: listed() splits on tab with maxsplit=2 (tests/run_drafts_support.py:94), and AC-01 also asserts the exact stdout bytes (tests/test_run_drafts_ac01.py:39-41), so neither the separator nor splitlines can hide an error. (2) There are no scalar or catalog helpers and no whole-table counts. Each test gets its own mkdtemp folder, cleaned up with addCleanup. (3) There is one file per AC, each with a single @ac(WF-166:AC-NN) tag that matches [ac] tag in .harness/config.toml:31. The support module is not test*.py, and Case defines no test methods. (4) The RED failures come from the missing script, not from an import or a fixture: setUp runs the real producers, and run_capture is loaded by path. (5) Each negative claim is observed from outside the code under test. AC-02 reads run.md and feedback.md bytes straight from disk (ac02:38-39) and checks that r2 has no used.json (ac02:40). AC-03 parses used.json with json.loads (ac03:23) and compares tree snapshots (ac03:36). AC-04 compares tree snapshots of the whole scratch folder, which covers the evals dir and used.json (ac04:46). Every row also checks that stdout is empty and that stderr is exactly one line. (6) The tests fit the approved Gherkin. AC-01 covers the folder-name trap (other-architecture-x), the header-shaped second line inside a fenced text, the used FB-05, the run with no feedback.md, and sorting by run then id. AC-02 covers the four-backtick run (render_run uses a five-backtick fence), the '## Files written' line inside a message plus the real trailing section, r2 with the same FB-02, and the exact case.yaml, prompt.md and grader bytes with an empty files/ folder. AC-03 runs both evals dirs. AC-04 has all seven rows. (7) Every named mutant is killed. AC-01: removing the tag filter adds FB-02 (fault) and FB-04 (liked). AC-02: a case.yaml without source_item fails the exact dict comparison. AC-03: not writing used.json fails ac03:23. AC-04: accepting any tag fails the fault/liked rows, and removing the skill check lets o1/FB-01, an unused test-idea, succeed, which the 'other' row catches.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-23T19:30:09+00:00 — architecture-reviewer <!-- agent-json:2f2cfb3115 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-02 (nothing from private/): no committed file holds run-record content. The tests build scratch records under tempfile.mkdtemp (tests/run_drafts_support.py:60). 'private/runs' appears only as the --runs-dir default path (tools/run_drafts.py:543, :552), not as content.",
    "NFR-EXP-01 is handled the way the plan says (pause 15e36fb9d2e9, answer A). The module docstring states it (tools/run_drafts.py:332-334) and so does the --evals-dir help (tools/run_drafts.py:548-551). The script deliberately does not check the path. The Consumer Summary part is still open in the plan (WF-166-run-drafts.md:157) and is due at /ticket-close.",
    "R-03 (guard never weakens silently): not reached. The diff touches no hook, Tier B list or scope rule."
  ],
  "findings": [],
  "uncertain": [
    "Scope: all 6 changed files are in allowed_paths (tools/run_drafts.py, tests/run_drafts_support.py, tests/test_run_drafts_ac01..04.py). The handoff records h scopecheck exit 0.",
    "R-01 / ADR-0005 / ADR-0006: tools/ is the repository's own tooling, outside the template/.harness/bin layer tree. tools/run_drafts.py imports only the stdlib (tools/run_drafts.py:337-344) and nothing imports it. So the layer rule and the 'a new module declares its layer in module_view.py' rule (ADR-0005:171) do not apply here. I read that rule as covering only template/.harness/bin modules. If it is meant to cover tools/ too, this needs a call from the human.",
    "Docs drift, not caused by this diff: docs/architecture-implementation.md:18 describes tools/ as module_view.py only. That was already stale for run_capture.py, run_feedback.py and slow_tests.py, and now also for run_drafts.py. The file is generated from tools/module_view.py (REPO_TREE), which is outside this ticket's allowed_paths, and the plan already lists this as out of scope (WF-166-run-drafts.md:109-110). A follow-up ticket should regenerate it.",
    "The implementation matches the approved plan's write order (tools/run_drafts.py:485-535). Argument checks come first (:490-501). Then come the exclusive flock on the run folder (:502-504), the stale .used.json.tmp cleanup under the lock (:505), and the used check first among the item checks, followed by the found and tag checks (:506-514). Next is the exclusive os.mkdir claim, where FileExistsError becomes the 'already exists' refusal (:517-520). Then the used.json mark through the fixed temp name and os.replace (:471-482, :524), then the case files (:525). A failure rolls back both the case folder and used.json (:526-532). load_used refuses an unreadable or non-object used.json instead of treating it as empty (:402-413).",
    "Contract coupling: read_items (tools/run_drafts.py:346, :356-383) and author_messages (:438-454) re-parse formats owned by tools/run_feedback.py (Item format) and tools/run_capture.py (render_run) instead of importing them. That fits the standalone-script shape the plan approved. The tests build their fixtures with the real producers (tests/run_drafts_support.py:30-37, :78-82), so a format change in either producer would show up in the tests. I did not open run_feedback.py to check the header regex against item_bytes line by line. The AC-01 and AC-02 tests passing against the real producer is the evidence for it."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-23T19:30:43+00:00 — tdd-reviewer <!-- agent-json:c029ec5aa2 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_run_drafts_ac02.py::MakeCase::test_the_case_folder_holds_exactly_the_draft_files and tests/test_run_drafts_ac03.py::UsedOnce::test_a_drafted_item_is_marked_used_and_refused_again both stay green without tools/run_drafts.py:209-215. The docstring (lines 171-172) says a failed write removes the case folder and puts used.json back, but no test makes a write fail. No AC covers this, so it does not block. If the claim is kept, it should be seen from outside: a receiver that really fails, such as a read-only graders/ path or a case.yaml path taken by a directory.",
      "suggested_name": "test_a_failed_case_write_removes_the_folder_and_restores_used_json",
      "target": "tools/run_drafts.py::make_case (rollback, lines 209-215)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_run_drafts_ac02.py::MakeCase::test_the_case_folder_holds_exactly_the_draft_files stays green without tools/run_drafts.py:128-129. run_capture.render_run (tools/run_capture.py:133) writes only '- <path>' lines after '## Files written' and never a fence, so the break never changes the output for a real run.md. The test does prove the in-message '## Files written' line is kept, which is the line the AC names. Either drop the break as unreachable or pin it with a run.md that has a fenced block after the section.",
      "suggested_name": "test_fenced_block_after_files_written_is_not_a_message",
      "target": "tools/run_drafts.py::author_messages (lines 128-129)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_run_drafts_ac01.py::ListUnused::test_prints_one_line_per_unused_test_idea_of_the_skill stays green without tools/run_drafts.py:47-51 (fence outside an item). The AC-01 trap header sits inside an item's fence, and the body loop at lines 61-63 consumes it. Without lines 55-56, an item with image citations (run_feedback.py:91) would be dropped silently, and no test saves an item with an image. Neither is an AC row. The image skip is reachable with the real producer and is worth a test.",
      "suggested_name": "test_list_shows_a_test_idea_saved_with_an_image",
      "target": "tools/run_drafts.py::read_items (lines 47-51, 55-56, 57-58)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_run_drafts_ac01.py::ListUnused::test_prints_one_line_per_unused_test_idea_of_the_skill stays green without the per-run sort at tools/run_drafts.py:117. run_feedback.py assigns ids in increasing order, so file order already equals id order. AC-01's ordering clause is therefore met by construction, not by this line. Informational only.",
      "suggested_name": "test_list_orders_items_by_number_not_by_file_order",
      "target": "tools/run_drafts.py::list_unused (line 117)"
    },
    {
      "blocking": false,
      "missing": "No test covers these refusals: no runs dir, used.json that is not JSON or not an object, a run folder with no readable meta.json, and a missing evals dir. Without line 179-180, a run with no meta.json crashes with an AttributeError traceback and exit 1 instead of a one-line exit 2. None of these is an AC row.",
      "suggested_name": "test_make_refuses_a_run_without_meta_json",
      "target": "tools/run_drafts.py::make_case / skill_runs / load_used (lines 79-80, 92-95, 179-180, 183-184)"
    }
  ],
  "deletion_answer": "Yes for every AC-bearing line. AC-01: removing the tag filter (line 115) is killed (mutant WF-166-AC-01-no-tag-filter). Removing the used filter adds FB-05. Removing the is_file guard (line 101) makes the run without feedback.md exit 2. Removing the meta.json skill filter (line 82) lists the 'other' trap run. AC-02: the source_item line is killed (mutant), and the whole case tree is compared byte for byte, including r2's used.json being absent. AC-03: without write_used (line 207) the item is not marked (mutant). Without the already-used check (line 190), the same-evals run fails on 'already exists' and not on 'already used', and the other-evals run succeeds, so the test fails both ways. AC-04: the tag check (line 196) and the skill check (line 181) are killed by mutants. Without the item-id check (line 173), the refusal becomes 'not found' with no 'not an item id', so the test fails. Without the run-name check (line 175), the refusal becomes 'no run record' with no 'not one folder name', so the test fails. The mkdir-exists branch (lines 201-203) is pinned by the 'already exists' row. Every row's tree() snapshot covers 'nothing written and used.json unchanged'. Deletion-insensitive lines are limited to non-AC hardening: the rollback, the Files written break, the read_items fence-outside-item skip and image skip, the per-run sort, and the meta, runs-dir and evals-dir refusals. All are listed above as non-blocking. Paths reviewed: /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-166/tools/run_drafts.py, /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-166/tests/run_drafts_support.py, /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-166/tests/test_run_drafts_ac01.py through test_run_drafts_ac04.py. No coverage floor is declared in AGENTS.md or [gates] full, so none is lowered.",
  "infrastructure": [
    {
      "notes": "tests/run_drafts_support.py (Case, make_record, add_item, drafts, tree). Not collected by discover (not test*.py). One AC tag per file, matching the [ac] tag format in .harness/config.toml:31.",
      "requirement": "scratch run records built by the real producers (run_capture.render_run, run_feedback.py) and a bytes subprocess runner",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
### What went well
- Every AC green on its first `h commit` attempt; all five mutants killed; tdd-reviewer RED and final READY,
  architecture-reviewer APPROVE at G2 with no findings.
- Settling the seam, the proof route and the named mutant per AC at normalize meant no route question later.
- Building test records with the real `run_feedback.py` subprocess and `render_run` pinned the read formats to their
  writers, not to a copy.

### What went wrong
- The inline clear-review found that strict UTF-8 reading of `run.md` could crash with a traceback; fixed in 8331297
  (surrogateescape, as `run_feedback.py` writes). No AC pinned it.
- G0b took about 49 minutes under fleet load and outran the 600 s foreground timeout; the full gate was then run in
  the background.
- `h ticket sync WF-166` would post to the unrelated GitHub PR #166 (WF-171); the human stopped its use.
- The gate logs held home paths and had to be redacted before going to `evidence/`.

### Root causes
- Local ticket ids collide with GitHub numbers; sync addresses by number (WF-171).
- Hardening lines (rollback, edge refusals) were written without an AC, so G2 lists them as unpinned (FU-2).

### Memory queue
Applied after the merge (2026-12-23):
- `macos-test-suite-quirks.md` (existing): the ~50 min G0b lesson was already there; added that `h mutant` runs committed
  tests (commit a new test before proving its mutant) and that `h audit` reads any `| AC-NN | ... |` row as a test row.
- `ticket-id-vs-pr-number.md` (existing): already covers the sync collision; unchanged.
