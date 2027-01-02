# WF-182: Gates: G0b selects an area's tests when they sit in a top-level tests folder, and says when it selects none

## Consumer Summary
- `commands.gates.gate.area_dirs(cfg, changed) -> (dirs, notes)`: a `test_dirs` entry **without** a glob character (`GLOB_CHARS = "*?["`) names the area's own test folder and is selected whenever the area is touched (a top-level `tests/<area>`). An entry **with** one keeps the old rule: each match whose parent holds a changed file.
- `gate.commands(cfg, scope, ticket, base, *, selection=None)`: G0b uses a precomputed `(dirs, notes)` when given; `run()` computes it once through `_g0b_selection(cfg, base)`.
- The G0b gate record gains `selected` (int) and `dirs` (repo-relative list) whenever `[gates] area` is set. An empty selection prints `==> G0b: selected 0 test directories, nothing to run` and records `ok`, `selected: 0`, `dirs: []`.
- Invariants: `area_always` is still added on top; `verify-only` areas and areas without `test_dirs` still only add notes.
- Gotchas: a plain entry naming a folder that does not exist is silently skipped (the glob yields nothing). The running copy (`.harness/`) gets the new rule and record keys only after the next tag is installed (`install.py --upgrade`).
- Tests: `template/.harness/tests/test_g0b_selection_ac0{1,2,3}.py`, helpers in `g0b_selection_support.py` (`G0bCase`, `g0b_config`).
- Follow-ups: see `## Follow-ups`.

## Context
G0b (`h gate g0b`) runs the other tests of every touched area. A pilot project with code under `src/<package>/<area>/` and tests under `tests/<area>/` saw G0b select no directory on all 8 tickets of its window, so G0b passed having run nothing. Source: issue #206 (F-010). Trace: NFR-91-03 (ASSUMPTION, as WF-157/177/179). Bug ticket: diagnosis first.

### Diagnosis
Evidence: `work/handoffs/harness/evidence/WF-182/repro.py` (a scratch project with areas `storage` (`paths = ["src/pkg/storage/**"]`, `test_dirs = ["tests/storage"]`), `api` (the same shape) and an in-tree control `inline` (`test_dirs = ["lib/*/tests"]`)), output in `work/handoffs/harness/evidence/WF-182/repro-before.txt` (run at `origin/main` 66ce47b, exit 0):

```
['src/pkg/storage/x.py'] -> ([], [])
['src/pkg/storage/x.py', 'tests/storage/test_x.py'] -> ([], [])
['tests/storage/test_x.py'] -> ([], [])
['lib/billing/x.py'] -> (['lib/billing/tests'], [])
glob tests/storage -> ['tests/storage']
```

1. Reproduction: `gate.area_dirs(cfg, ["src/pkg/storage/x.py"])` returns `([], [])`: no directory and no note.
2. Smallest failing input: one area, one literal `test_dirs` entry `tests/storage`, one changed file `src/pkg/storage/x.py`.
3. Hypotheses:
   - H1 (confirmed): the parent rule drops it. `area_dirs` (`template/.harness/bin/commands/gates/gate.py:96-101`) keeps a match only when a changed file of the area starts with the match's parent; the parent of `tests/storage` is `tests/`, and no file of the area lives there. Ruled out if case 1 selected `tests/storage`: it did not.
   - H2 (ruled out): the ticket's own new tests under `tests/storage/` select it. Case 2 still selects nothing: `area_dirs` keeps only changed files that match the area's `paths` (`gate.py:76-80`), and `tests/storage/test_x.py` is not under `src/pkg/storage/**`. That is why no ticket selected anything, even those with new tests.
   - H3 (ruled out): the glob does not match the folder. `cfg.root.glob("tests/storage")` returns it (last line).
   - H4 (ruled out): the in-tree rule is broken in general. The control `lib/*/tests` with `lib/billing/x.py` selects `lib/billing/tests`.
   - H5 (out of reach): the pilot had no `test_dirs`. `h config` would have warned (`config.py:299-300`), and the retro names the directories; not testable from here, and H1 explains the symptom alone.
4. Also silent today: the empty selection prints only `note no test directory selected` and `==> G0b: nothing to run`, and the gate record is `{"ok": true, "ran": [], "note": "nothing to run"}` (`gate.py:146-147, 260-262`). It does not say that it selected 0 directories.

### The fix
A `test_dirs` entry with no glob character (`*`, `?`, `[`) names the area's own test directory: selected whenever the area has a changed file. An entry with a glob character keeps the parent rule (`src/*/tests` with `src/billing/x.py` selects `src/billing/tests` only). Every G0b run records `selected` (a count) and `dirs` (the list) in its gate record; an empty selection prints `==> G0b: selected 0 test directories, nothing to run`.

Why the state's gate record and not the `gate_run` signal named in the ticket draft: `gate_run` is the slow-run telemetry (a run of 10 minutes or more, `gate.py:186-201`) that the fleet reads to explain a silence (`commands/many/fleet.py:1114`) and the scorecard counts; emitting it on every G0b would change what it means.

### ACs (approved: pause becb662be340, A)
Seam for every AC: `h gate g0b <ID> --base main` through `gate.main`, in a `GitRepoCase` project whose `[gates] area` is `python3 tools/area.py {area_dirs}` (the argument logger of `test_ticket_gate_cycle.py:190-195`, which writes its arguments to `.harness/run/area.log`), and the ticket state read with `state.read`. One test file per AC, since `[ac] run` and `h mutant` run whole files: `template/.harness/tests/test_g0b_selection_ac01.py`, `_ac02.py`, `_ac03.py`, tagged `@ac(WF-182:AC-NN)`, with their configs and the logger in `template/.harness/tests/g0b_selection_support.py`. Each config *replaces* the support's `[areas.core]` (`paths = ["src/**"]`, `support.py:26-27`): `_area_of` takes the first matching area (`gate.py:66-70`), so a catch-all core would swallow `src/pkg/storage/x.py`.

- **AC-01 (the regression): a top-level tests folder of the touched area is selected.** Given a project whose only areas over `src/` are `storage` (`paths = ["src/pkg/storage/**"]`, `test_dirs = ["tests/storage"]`) and `api` (`paths = ["src/pkg/api/**"]`, `test_dirs = ["tests/api"]`), both folders existing, no `area_always` · When the branch changes only `src/pkg/storage/x.py` and `h gate g0b` runs · Then it exits 0 and the area command received exactly one argument, the absolute path of `tests/storage` (not `tests/api`), and the state's G0b record has `selected = 1`, `dirs = ["tests/storage"]`. Proof: pin+mutant: the pin passes, and fails when the literal-entry rule is removed (every entry goes through the parent rule again).
- **AC-02 (edge, existing behaviour): the in-tree layout keeps selecting only the touched module's tests.** Given `test_dirs = ["src/*/tests"]`, folders `src/app/tests`, `src/billing/tests`, `src/shared/tests` and `area_always = ["src/shared/tests"]` · When the branch changes only `src/billing/x.py` and `h gate g0b` runs · Then the area command received exactly `src/billing/tests` and `src/shared/tests` (absolute), and not `src/app/tests`. Proof: pin+mutant: the pin passes, and fails when a glob entry selects every match whatever its parent. A guard of existing behaviour (already pinned in essence by `test_g0b_selects_touched_area_dirs_plus_area_always_as_absolute_paths`): green at RED by design.
- **AC-03 (error/edge): an empty selection is visible.** Given `test_dirs = ["src/*/tests"]`, no `area_always`, and a change only in `src/lonely/x.py` (no `src/lonely/tests`) · When `h gate g0b` runs · Then it exits 0 as today, the area command is not run (no `area.log`), its output has the line `==> G0b: selected 0 test directories, nothing to run`, and the state's G0b record has `ok = true`, `selected = 0`, `dirs = []`. Proof: pin+mutant: the pin passes, and fails when `selected` is dropped from the record (AC-01's `selected = 1` kills it too).

Out of scope (recorded, not pinned): a change only under `tests/storage/` belongs to no area (it is outside `src/pkg/storage/**`), so G0b still selects nothing for it; after this ticket that run says `selected 0 test directories`. A project that wants it selected adds `tests/storage/**` to the area's `paths`.

Proof routes: `[runtime]` is not configured, so G1 is N/A; every AC is `pin+mutant`. No `none` route.

### allowed_paths (approved)
| Glob | Why |
|---|---|
| `template/.harness/bin/commands/gates/gate.py` | `area_dirs`, its docstring, the G0b record and output in `run` |
| `template/.harness/tests/test_g0b_selection_ac0*.py` | the AC tests, one file per AC |
| `template/.harness/tests/g0b_selection_support.py` | their configs and the argument logger |
| `docs/architecture-implementation.md` | lists every harness test module; `tools/module_view.py --check` fails on a new one it lacks |
| `template/.harness/config.toml` | the `test_dirs` comment names both rules |
| `template/.harness/bin/commands/gates/README.md` | sweep hit: the `gate.py` row describes the G0b selection |

### Scope sweep
- `area_dirs` consumers: `gate.commands` (same file); `tests/test_bench_real_ac07.py:66` calls `area_dirs` with `test_dirs = ["tests"]` (a literal whose parent is the root: already selected whenever the area is touched, unchanged) → no hit.
- The G0b gate record: nothing reads `ran` or `note` of a gate record (`git grep '"ran"\|get("note")'`: only `gate.py`) → adding `selected` and `dirs` breaks no reader.
- The output line `nothing to run`: no test asserts it (`git grep "nothing to run"`: only `gate.py:260`) → no hit.
- Docs that describe the selection rule: `gate.py` docstring (in scope), `template/.harness/config.toml:17` (in scope), `template/.harness/bin/commands/gates/README.md:13` → hit, added. `examples/stacks/reference-monorepo/config.toml:21` ("G0b runs the tests of every touched app") stays true → no hit.
- This repository's own G0b: `[gates] area` does not use `{area_dirs}`, so the wider selection of `template/.harness/tests` changes nothing here → no hit.
- `.harness/checklists/scope-sweep.md` has no items → nothing to record.
- New public identifiers: none planned (record keys `selected`, `dirs`) → no hit.

### tdd-reviewer plan (1st): NEEDS_REVISION, folded in
- One file per AC (blocking): done, new files and `docs/architecture-implementation.md` added to allowed_paths.
- AC-01 fixture must replace the catch-all core: stated in the seam and the Given.
- AC-03's `selected = 1` clause moved to AC-01's Then.
- AC-02 marked green at RED (a guard).
- Test-only change (H2) edge: recorded as out of scope.

## Impact Analysis
- Touches: `template/.harness/bin/commands/gates/gate.py` (`area_dirs`: the literal-entry rule; `commands`: takes the selection computed by `run`; `run`: the G0b record gains `selected` and `dirs`, the empty label names the count; module docstring) · `template/.harness/config.toml` (`test_dirs` comment) · `template/.harness/bin/commands/gates/README.md` (the `gate.py` row) · new tests `template/.harness/tests/test_g0b_selection_ac01..03.py` + `g0b_selection_support.py` · `docs/architecture-implementation.md` (regenerated by `tools/module_view.py`).
- Riskiest: (1) the literal rule widens selection for a literal in-tree entry (`src/billing/tests` declared literally is now selected on any change of its area): intended, the area declared it as its own; (2) `[` counts as a glob character because `cfg.root.glob` (pathlib) treats it as a class, though the harness glob language does not (memory: harness glob language); (3) `commands()` keeps its 4-argument call shape (tests call `gate.commands(cfg, "full", "T-1", None)`), so the selection is a keyword-only addition.
- Blast radius: every installed project's G0b after the next upgrade. Projects with top-level `tests/<area>` folders start running them at G0b (the point of the ticket); a red test there now stops G0b instead of G2. In-tree glob projects: unchanged. This repository: `[gates] area` ignores `{area_dirs}`, no change. Nothing reads the gate record's extra keys.
- Dependency manifest (re-checked against the code, unchanged):

  | Dependency | Kind | Declared in | Present? | Action |
  |---|---|---|---|---|
  | none (stdlib `pathlib` glob, already used) | — | — | yes | proceed |


## Plan
Not structural: one function's rule and one record's keys in an existing module; no new module under `bin/`, no schema, no ADR, so no architecture-reviewer. `[ac] red = "all"`: RED for all three, then GREEN in order.

Production shape (`gate.py`):
```python
GLOB_CHARS = "*?["   # an entry without one names the area's own test folder

# area_dirs, per pattern:
own = not any(ch in pattern for ch in GLOB_CHARS)
...
if own or any(f.startswith(prefix) for f in files):
    dirs.add(rel)

# commands(cfg, scope, ticket, base, *, selection=None): g0b uses `selection` when given
# run(): for g0b with [gates] area configured, selection = area_dirs(cfg, changed_files(...)) once;
#   the record gains {"selected": len(dirs), "dirs": dirs}; empty label "selected 0 test directories, nothing to run"
```

- [x] AC-01: the literal-entry rule in `area_dirs`; record keys in `run`. Test `test_g0b_selection_ac01.py`: storage/api config (no core over `src/**`), change `src/pkg/storage/x.py`, commit, `gate.main(["g0b", "T-1", "--base", "main"])` → 0, `area.log` == `[<root>/tests/storage]`, record `selected == 1`, `dirs == ["tests/storage"]`. Mutant `WF-182-AC-01-no-own-rule.diff`: `if own or any(...)` → `if any(...)`.
- [x] AC-02 (guard, green at RED): test `test_g0b_selection_ac02.py`: `src/*/tests` + `area_always = ["src/shared/tests"]`, change `src/billing/x.py` → `area.log` == `[<root>/src/billing/tests, <root>/src/shared/tests]`. Mutant `WF-182-AC-02-any-parent.diff`: `if own or any(f.startswith(prefix) for f in files)` → `if True`.
- [x] AC-03: the empty label and `selected = 0`. Test `test_g0b_selection_ac03.py`: `src/*/tests`, no `area_always`, change `src/lonely/x.py` → 0, no `area.log`, output has `==> G0b: selected 0 test directories, nothing to run`, record `ok`, `selected == 0`, `dirs == []`. Mutant `WF-182-AC-03-no-selected.diff`: the `"selected": len(dirs)` entry removed from the record.
- [x] Docs promise (carried by AC-01): the `gate.py` docstring, the `test_dirs` comment in `template/.harness/config.toml` and the README `gate.py` row name both rules and the record keys.
- [x] `docs/architecture-implementation.md` regenerated (`python3 tools/module_view.py`) for the four new test modules; `--check` exit 0.


## Progress
- [x] Load: branch `fix/WF-182-g0b-top-level-tests` from `origin/main` 66ce47b; no declared dependencies; no ask-once gate.
- [x] Diagnosis: reproduced (H1 confirmed), evidence under `evidence/WF-182/`.
- [x] Normalize: tdd-reviewer plan NEEDS_REVISION → revised → READY; approved (pause becb662be340, A); guard armed; impact analysis and plan written (not structural).
- [x] RED: tests `test_g0b_selection_ac01..03.py` + `g0b_selection_support.py`; `h trace WF-182 --expect red` exit 0 (AC-01, AC-03 assertion failures; AC-02 green by design); tdd-reviewer RED: READY.
- [x] GREEN: AC-01 `230421c` (literal-entry rule, record keys, docs, module view); AC-02 no production change (guard); AC-03 `5e8268e` (empty label, record on the empty branch). One attempt each.
- [x] Mutants saved under `work/handoffs/harness/mutants/`: `WF-182-AC-01-no-own-rule.diff`, `WF-182-AC-02-any-parent.diff`, `WF-182-AC-03-no-selected.diff`; `h mutant` prints `"result": "killed"` for each.
- [x] G0 `h trace WF-182` ok; G0-scope `h scopecheck WF-182` exit 0, no violations.
- [x] G1: N/A (not configured): no `[runtime]` in `.harness/config.toml`; every AC is pin+mutant, mutants killed above.
- [x] G0b `h gate g0b WF-182` exit 0 (area[0] unittest discover rc=0, area[1] template selftest rc=0). The record has no `selected`/`dirs`: the running copy is the installed tag, not `template/`.
- [x] G2: tdd-reviewer final READY (deletion question: every branch sensitive; non-blocking notes: `selection=` is an untestable refactor; optional edge pins for a missing plain folder and a `[...]` entry); not structural, no sensitive surface, so no architecture- or security-reviewer. `h gate full WF-182` exit 0 (selftest rc=0, full[0] rc=0).

## Current state
Done: PR #217 merged as `200f88d` (merge pause 1b94645328d7 resolved `merged`); `h review finalize` set `done` and released the guard. Reviewed `5e8268e`; final head `94b28c0` (a merge of `main` after WF-183, no change of ours); CI green on both. Memory queue applied (harness-glob-language.md). Chore PR ships the ticket file, this handoff, `evidence/WF-182/`, the three mutant diffs and the signals.

## Next steps
none: the ticket is closed once the chore PR merges.

## Environment & constraints
- One test file: `cd template/.harness/tests && PYTHONPATH="$PWD/../bin" python3 -m unittest -q test_g0b_selection_ac01` (one file per AC).
- Never run `h ticket sync` under /fleet (it posts to an unrelated PR).

## Agent Outputs
<!-- appended by the SubagentStop hook -->

### 2027-01-02T14:58:31+00:00 — tdd-reviewer <!-- agent-json:e9d1432b78 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "Fixture pitfall: GitRepoCase's config declares [areas.core] paths = [\"src/**\"] (template/.harness/tests/support.py:26-27), and gate._area_of returns the first area that matches (gate.py:66-70). If the test adds storage/api after core, src/pkg/storage/x.py is counted as core, and the test still fails after the fix for a reason that has nothing to do with the fix. The Given must say that storage and api are the only src areas (core removed or narrowed), or that they are declared before core.",
        "The Given says there is no area_always, so the test cannot reuse G0B_CONFIG/Gates (test_ticket_gate_cycle.py:185-209, which sets area_always = [\"src/shared/tests\"]). It needs its own config and class."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Given: a config whose [areas] are exactly storage (paths=[\"src/pkg/storage/**\"], test_dirs=[\"tests/storage\"]), api (the same shape) and ops; no core area covers src/**; no area_always. Keep the rest of the AC. It is a real regression test: repro-before.txt line 1 shows ([], []) at 66ce47b. Under the mutant no area.log is written, so the exact-argument assertion fails.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "This is existing behaviour, already pinned in essence by test_g0b_selects_touched_area_dirs_plus_area_always_as_absolute_paths (test_ticket_gate_cycle.py:237-244, change in src/app, expects src/app/tests plus src/shared/tests). The new test only guards the in-tree rule against the new literal-entry branch. That is acceptable, but record it as a guard and do not expect it to be red at RED.",
        "The named mutant ('a glob entry selects every match whatever its parent') is killed, because the exact-list assertion excludes src/app/tests."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "none needed beyond marking it green at RED (a pin of existing behaviour) in the plan",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "The second clause ('after the AC-01 run, selected = 1, dirs = [\"tests/storage\"]') ties this AC to AC-01's top-level fixture. If the ACs are split into one file each (see coverage_gaps), this test has to build that fixture itself, or the clause moves to AC-01's Then.",
        "The negative claim 'area command is not run' is observed from outside the code, through the absence of .harness/run/area.log written by the real subprocess. Good.",
        "The named mutant (drop 'selected' from the record) is killed by the selected == 0 and selected == 1 assertions. Neither a dropped 'dirs' key nor the old output label is covered by a named mutant, but both are asserted, so the pin catches them too."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Either move the selected=1/dirs=[\"tests/storage\"] assertion into AC-01's Then, or state that the AC-03 test sets up its own top-level-layout project for that half",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "One test file would carry the tags of AC-01, AC-02 and AC-03. [ac] run (.harness/config.toml:33) runs whole files, so AC-01's GREEN trace would also run AC-03's still-red test and fail. h mutant also runs one whole test file per pin. Put each AC in its own file, following the repository's precedent (template/.harness/tests/test_arbiter_receipt_ac01.py..ac05.py). Add the new files, plus docs/architecture-implementation.md (it lists every test module and is checked by tools/module_view.py --check, see docs/architecture-implementation.md:84-88), to allowed_paths.",
      "suggested_name": "template/.harness/tests/test_g0b_selection_ac01.py, test_g0b_selection_ac02.py, test_g0b_selection_ac03.py",
      "target": "template/.harness/tests/test_ticket_gate_cycle.py (planned home for all three AC tests)"
    },
    {
      "blocking": false,
      "missing": "The AC-01 fixture must keep src/pkg/storage/x.py out of the catch-all core area (support.py:26-27, first match wins at gate.py:66-70). Otherwise the pin is red after the fix and costs a GREEN attempt.",
      "suggested_name": "test_g0b_selects_the_top_level_tests_folder_of_the_touched_area",
      "target": "template/.harness/bin/commands/gates/gate.py::area_dirs (AC-01 fixture)"
    },
    {
      "blocking": false,
      "missing": "Optional edge: a change to tests/storage/test_x.py alone (H2) belongs to no area, so G0b still selects nothing. The new AC-03 output makes that visible, but no AC pins it. Either state it as out of scope or add it as an Examples row to AC-03.",
      "suggested_name": "test_g0b_reports_zero_dirs_for_a_test_only_change",
      "target": "template/.harness/bin/commands/gates/gate.py::area_dirs"
    }
  ],
  "infrastructure": [
    {
      "notes": "template/.harness/tests/support.py (GitRepoCase) and test_ticket_gate_cycle.py:190-209 (AREA, Gates.setUp). No test doubles are planned: real git, a real subprocess and the real state file. Good.",
      "requirement": "GitRepoCase project with a real git base, the tools/area.py argument logger, gate.main and state.read",
      "status": "EXISTS"
    },
    {
      "notes": "G0B_CONFIG hard-codes area_always and keeps core = src/**. Build new config constants in the per-AC test files (or a shared helper inside allowed_paths) that replace [areas.core] rather than append to it.",
      "requirement": "Config and fixture for the top-level layout (areas storage/api only over src/pkg, folders tests/storage and tests/api, no area_always) and for the empty selection (no area_always)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-182/repro.py and repro-before.txt are both present",
      "requirement": "Diagnosis evidence cited by the plan",
      "status": "EXISTS"
    },
    {
      "notes": "The checklist has no item ids (.harness/checklists/scope-sweep.md:1-6), so none is missing. The sweep entries recorded in the handoff are consistent with gate.py.",
      "requirement": "Scope sweep results for .harness/checklists/scope-sweep.md items",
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

### 2027-01-02T14:59:28+00:00 — tdd-reviewer <!-- agent-json:8513f3007c -->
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
      "issues": [
        "Guard of existing behaviour, green at RED by design, now stated in the AC. Its mutant (a glob entry selects every match) is killed because the expected list is exact and excludes src/app/tests."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Note only: the parenthetical 'AC-01's selected = 1 kills it too' plays no part in the AC-03 proof, because h mutant runs one test file. The AC-03 file kills the mutant by itself through its selected == 0 assertion, so the proof holds."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [],
  "infrastructure": [
    {
      "notes": "Declared in the allowed_paths draft. The glob test_g0b_selection_ac0*.py uses only '*' (the harness glob language). unittest discovery (test*.py) does not collect the support module as a test module.",
      "requirement": "Per-AC test files (template/.harness/tests/test_g0b_selection_ac01.py, test_g0b_selection_ac02.py, test_g0b_selection_ac03.py) and a shared support module (template/.harness/tests/g0b_selection_support.py) inside allowed_paths",
      "status": "EXISTS"
    },
    {
      "notes": "In allowed_paths. tools/module_view.py generates it from every .py under the template (tools/module_view.py:229-230). Regenerate it with `python3 tools/module_view.py` so that --check passes. docs/architecture.md lists no test modules (0 matches), so it needs no change.",
      "requirement": "docs/architecture-implementation.md updated for the new modules",
      "status": "EXISTS"
    },
    {
      "notes": "Planned for g0b_selection_support.py, to be written at RED. The first-match pitfall (gate.py:66-70) is now stated in the seam and in AC-01's Given.",
      "requirement": "Top-level-layout config that replaces [areas.core] (support.py:26-27) and sets no area_always; argument logger",
      "status": "INCOMPLETE"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-182/repro.py and repro-before.txt are present. AC-01 is a true regression: repro-before.txt shows ([], []) at 66ce47b.",
      "requirement": "Diagnosis evidence",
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

### 2027-01-02T15:04:24+00:00 — tdd-reviewer <!-- agent-json:4885aad237 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Note, not a RED helper defect. gate.run has two record_gate calls: the empty branch at gate.py:262-263 and the normal branch at gate.py:270-271. AC-03 only reaches the empty branch, so it kills the mutant only if the mutant removes `selected` from the record that branch writes (or from a dict both branches share). If GREEN adds `selected` in both places, write the mutant diff against the empty-branch record. A diff against the normal branch would survive this file.",
      "suggested_name": "work/handoffs/harness/mutants/WF-182-AC-03-no-selected.diff (target the empty-branch record)",
      "target": "template/.harness/tests/test_g0b_selection_ac03.py:23 (mutant WF-182-AC-03-no-selected.diff)"
    },
    {
      "blocking": false,
      "missing": "Note, not a defect. The log is parsed by splitting on newline. That is safe here: each path is a resolved mkdtemp root plus a fixed suffix, so it holds no newline, and both callers (ac01.py:31, ac02.py:19-20) compare the whole list exactly, which also checks the count. An area command run with no arguments would read as [''] and still fail the exact comparison.",
      "suggested_name": "none needed",
      "target": "template/.harness/tests/g0b_selection_support.py:65 (G0bCase.received)"
    }
  ],
  "infrastructure": [
    {
      "notes": "template/.harness/tests/g0b_selection_support.py:34-68. The CORE block matches the dedented support.CONFIG exactly (support.py:26-28), and the guard at line 27 fails the import if that changes. Replacing '[gates]\\n' keeps light/typecheck from support.GIT_CONFIG (support.py:88-90). The log sits under the gitignored .harness/run/ of a fresh mkdtemp root per test, so the tests are hermetic. `git branch -f main` after the fixture commit means changed_files (scopecheck.py:25-29, main...HEAD) sees only the file each test changes.",
      "requirement": "G0bCase fixture: git repo, logging area command, state armed, main moved to the fixture commit",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2027-01-02T16:07:21+00:00 — tdd-reviewer <!-- agent-json:5825f5594d -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Non-blocking note: passing a precomputed selection from run() into commands() only refactors the code. If you delete it, commands() falls back to _g0b_selection() and gets the same result, so no test can tell the difference. This is expected for a refactor and does not make any test vacuous. It is not a behaviour branch.",
      "suggested_name": null,
      "target": "template/.harness/bin/commands/gates/gate.py::commands (selection= keyword) and ::_g0b_selection"
    },
    {
      "blocking": false,
      "missing": "Non-blocking: no test covers a plain test_dirs entry that names a folder that does not exist. It should select nothing, because Path.glob only yields existing paths. No test covers a '[...]' character-class entry either. Both are optional edge pins; neither is a deletion-sensitivity gap.",
      "suggested_name": "test_missing_plain_test_dir_selects_nothing",
      "target": "template/.harness/bin/commands/gates/gate.py::area_dirs (own rule, GLOB_CHARS '[')"
    }
  ],
  "deletion_sensitivity": {
    "gate.py:101-102 (empty selection means the area command does not run)": "Sensitive. test_g0b_selection_ac03.py:19 checks from outside the code under test that the area log does not exist.",
    "gate.py:123,145 (**picked on the green path)": "Sensitive. Without it, the record has no 'selected'/'dirs', and test_g0b_selection_ac01.py:31-32 fails.",
    "gate.py:132-133 (the 'selected 0 test directories' label)": "Sensitive. test_g0b_selection_ac03.py:20 compares the exact output line.",
    "gate.py:136 (**picked on the empty path)": "Sensitive. Without it, the 'selected == 0' and 'dirs == []' assertions at test_g0b_selection_ac03.py:23-24 fail. Mutant WF-182-AC-03-no-selected.diff was killed.",
    "gate.py:71,79 (own rule: 'own or ...')": "Sensitive. Without it, tests/storage is dropped: its parent is 'tests/', and the only changed file is src/pkg/storage/x.py. The area command never runs, so test_g0b_selection_ac01.py:27-28 fails. Mutant WF-182-AC-01-no-own-rule.diff was killed.",
    "gate.py:79 (parent-prefix check for glob entries)": "Sensitive. If a glob entry is forced to select every match, src/app/tests is also received, and the exact-list assertion at test_g0b_selection_ac02.py:21-22 fails. Mutant WF-182-AC-02-any-parent.diff was killed."
  },
  "infrastructure": [
    {
      "notes": "template/.harness/tests/g0b_selection_support.py (G0bCase, g0b_config). Each test case gets its own temporary repo. The area log is read with split('\\n') and compared exactly against absolute paths, which cannot contain a newline, so the comparison is sound.",
      "requirement": "G0b fixture: GitRepoCase project with a logging [gates] area command, a branch cut from main, and the ticket state armed",
      "status": "EXISTS"
    },
    {
      "notes": "test_g0b_selection_ac01.py, ac02.py and ac03.py each carry exactly one tag: @ac(WF-182:AC-01), AC-02 and AC-03.",
      "requirement": "One test file per AC (because [ac] run runs whole files)",
      "status": "EXISTS"
    },
    {
      "notes": "docs/architecture-implementation.md:9,17-19",
      "requirement": "Test files registered in docs/architecture-implementation.md",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": "No coverage floor is declared in AGENTS.md. The tests sit in template/.harness/tests with the stdlib unittest conventions. All changed files are within allowed_paths. The ticket's Scope line names test_ticket_gate_cycle.py, but the approved ACs moved to one file per AC, which is consistent with the [ac] run rule.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | G2 tdd-reviewer final (non-blocking): edge pins for a plain `test_dirs` entry naming a missing folder and for a `[...]` entry | drop: the missing folder is skipped exactly as before the fix; `[` is in `GLOB_CHARS`, so a class entry follows the glob rule the AC-02 guard already pins | — |
| FU-2 | G2 tdd-reviewer final (non-blocking): the `selection=` keyword is a pure refactor no test can tell apart | drop: no behaviour to pin; G0b output and record are pinned by AC-01..03 | — |

## Post-mortem
### What went wrong
- The first scripted edit of `area_dirs` assumed the wrong indentation and did not apply; caught by re-reading the function. No effect on the result.
- One `h commit` output was piped into `| tail` against the quiet-output rule; the commit succeeded, later runs used `h quiet` or a log file.
- Phase `g1` was set before the G0b result came back; G0b was green, so no harm, but the order was wrong.
### Finding files
none: `gate.py` `area_dirs` was the first hit for `test_dirs`.
### Missing automated checks
- G0b passing with zero selected directories was invisible in the gate record until this ticket; the new `selected` key makes it countable, but nothing yet warns when `selected == 0` across many tickets (a retro can now measure it).
### Standards
- A config entry that is a plain path and one that is a glob deserve explicit, documented semantics; the docstring, the config comment and the README row now name both.
### Expensive calls
- The 37-test gate-cycle suite (about 130 s) run once as a regression check; worth it, but one file per AC kept the per-AC traces cheap.
### Instructions that changed nothing
none.
### Missing information
none: the pilot report in #206 named the layout precisely.
### Memory queue
- harness-glob-language.md: G0b `test_dirs` — an entry with no `*?[` is the area's own folder, selected whenever the area is touched (WF-182); a glob keeps the parent-prefix rule.
