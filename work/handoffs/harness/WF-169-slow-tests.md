# WF-169: Tests: find why the unit suite takes about 55 minutes

## Consumer Summary
`python3 tools/slow_tests.py [--top N] [--start-dir DIR]` (defaults 20 and `tests`) discovers tests as
`python3 -m unittest discover -s DIR` does, runs them once in process, and prints the N slowest to stdout, one line
each, `<seconds, 2 decimals>s  <test id>`, slowest first, and nothing else. Stderr gets the tests' own output, the
summary `ran N tests in X.XXs; F failed, E errors` and one `FAIL: <id>` / `ERROR: <id>` line per bad test.
- Exit 0 when the suite passes, 1 when any test fails or errors (the timings are still printed), 2 when `--top` is not
  an integer of at least 1 (argparse refuses before any test runs).
- A test's time is wall clock from `startTest` to `stopTest` (`TimingResult`, `tools/slow_tests.py`).
- Gotchas: `setUpClass`/`setUpModule`/`tearDown*Class` time is in no test's time, so a slow class fixture is invisible
  (FU-2, in WF-173); discovery runs before stdout is redirected, so anything a test module prints while it is imported reaches
  stdout (FU-3). Stdlib only; nothing imports it.

## Context
FU-5 of WF-163: `python3 -m unittest discover -s tests` took 51 to 58 minutes for 739 to 742 tests, so G0b and
`h gate full` each cost about an hour. This ticket only measures: a stdlib script, `tools/slow_tests.py`, runs the
suite once and lists the slowest tests. Fixing them is a ticket of its own, once the list exists (NFR-EXP-01).

## Acceptance criteria (approved, pause f2a341a1511e)

Command: `python3 tools/slow_tests.py [--top N] [--start-dir DIR]`. `--top` defaults to 20, `--start-dir` to
`tests`. The script discovers tests as `python3 -m unittest discover -s DIR` does (pattern `test*.py`, top-level
directory = DIR) and runs them once, in process. A test's time is the wall-clock seconds from its `startTest` to its
`stopTest`. Stdout holds one line per listed test, `<seconds, 2 decimals>s  <test id>` (the id is unittest's
`test.id()`), slowest first, and nothing else. Stderr holds a summary line (tests run, total seconds, failures) and
the id of every failing or erroring test.

Fixture folders are always built under a fresh temporary directory, never under `tests/`, so the real suite never
collects them.

### AC-01: The slowest tests are listed in order
Given a made-up test folder with one module holding three tests, `test_a` sleeping 0.30 s, `test_b` 0.05 s and
`test_c` 0.60 s (so discovery order is neither the expected order nor its reverse), each printing a line to stdout
When the script runs on it with `--top 2 --start-dir <folder>`
Then it exits 0, and stdout is exactly two lines, each matching `^\d+\.\d{2}s  <test id>$`: `test_c`, then `test_a`,
each with seconds at least its sleep (the tests' own prints do not reach stdout)
Seam: `tools/slow_tests.py` command line
Proof: pin+mutant — the order test passes, and fails when the sort is reversed

### AC-02: A failing suite is reported, not hidden
Given a made-up test folder with one passing test, one failing test (an assertion) and one erroring test (it raises
`RuntimeError`)
When the script runs on it
Then it exits 1, stdout holds exactly one timing line for each of the three tests, and stderr names the failing
test's id and the erroring test's id
Seam: `tools/slow_tests.py` command line
Proof: pin+mutant — the test passes, and fails when the exit code is always 0

### AC-03: `--top` beyond the suite lists everything; a `--top` that is not a positive integer runs nothing
Given a three-test folder whose tests each write a marker file next to their own module when they run, built afresh
for each run
When the script runs with `--top 5`, and on separate fresh folders with `--top 0`, `--top -1` and `--top x`
Then `--top 5` exits 0 with exactly three timing lines; each refusal exits 2 with empty stdout, and no marker file
exists in its folder (no test ran)
Seam: `tools/slow_tests.py` command line
Proof: pin+mutant — the refusal test passes, and fails when the positive-integer check is removed (any integer taken;
`--top 0` and `--top -1` then run the tests)

### tdd-reviewer (plan) findings folded in (verdict READY)
- AC-01: fixture names reordered so an unsorted (discovery-order) result also fails; exact line format asserted.
- AC-01: the fixture tests print, and stdout must still be only the timing lines (the run is in process).
- AC-02: an erroring test added next to the failing one; stderr must name both.
- AC-03: each run gets a fresh folder, so the `--top 5` markers cannot spoil the refusal checks.
- Fixtures live under a temporary directory, never under `tests/`.
- The ticket file gets AC-03 and the reworded ACs at approval.

## allowed_paths
- `tools/slow_tests.py`: the script.
- `tests/test_slow_tests_ac*.py`: one test module per AC.
- `tests/slow_tests_support.py`: the fixture-folder builder and the subprocess runner the three test modules share.

## Scope sweep
- New identifier `slow_tests` grepped across `tests/`, `template/`, `tools/`, config: no hit.
- Generated docs (`tools/module_view.py --check`): they list neither `tools/run_*.py` nor any `tools/` file by name,
  so a new tool does not stale them: no hit.
- No contract changes: no existing code or test is touched.
- `.harness/checklists/scope-sweep.md`: no items listed (template only), so no ids to record.

## Impact Analysis
- **Touched:** new files only: `tools/slow_tests.py`, `tests/slow_tests_support.py`, `tests/test_slow_tests_ac0{1,2,3}.py`.
  No existing module imports or is imported by the script; the harness (`template/`) is not touched.
- **Riskiest points:**
  - the run is in process: a test's own prints (and `unittest`'s streaming) must not reach stdout, which carries only
    the timing lines. Tests are run through a `TestResult` subclass, never a `TextTestRunner` on stdout; `sys.stdout`
    is redirected to stderr while the suite runs (`contextlib.redirect_stdout(sys.stderr)`);
  - the fixture folders must never sit under `tests/`, or the real `unittest discover -s tests` collects the sleeping
    and failing fixture tests;
  - module names: discovery imports the fixture module by name with the start dir on `sys.path`; it runs in a
    subprocess per test call, so names cannot clash with the real suite's modules already imported.
  - known limit (approved out of scope): `setUpClass`/`setUpModule` time is in no test's time.
- **Blast radius:** none outside the new files; the full gate gains three small test modules (about 3 s of sleeps).
- **Dependency manifest (re-checked against the code):** stdlib only (`argparse`, `contextlib`, `sys`, `time`,
  `unittest`); no package, contract, infra or secret. No new row; the ask-once gate stays closed.

## Plan (by AC)
Mutants are saved at `work/handoffs/harness/mutants/WF-169-AC-NN-<name>.diff` before G1.

**Support (`tests/slow_tests_support.py`):** `Case(unittest.TestCase)` with `folder(**tests)` writing a module
`test_fixture.py` under `tempfile.mkdtemp()` (cleaned by `addCleanup`), and `run(*args)` running
`sys.executable tools/slow_tests.py …` as a subprocess, returning `CompletedProcess` (text). `LINE` is the regex
`^(\d+\.\d{2})s  (\S+)$`.

### AC-01
- [ ] Production: `main(argv)` parses `--top` and `--start-dir`; `TimingResult(unittest.TestResult)` records
  `time.perf_counter()` at `startTest` and appends `(seconds, test.id())` at `stopTest`; the suite is
  `unittest.TestLoader().discover(start_dir, top_level_dir=start_dir)`; timings are `sorted(…, reverse=True)` and the
  first `top` printed as `f"{s:.2f}s  {id}"`.
- [ ] Test `tests/test_slow_tests_ac01.py`: fixture a=0.30, b=0.05, c=0.60, each printing; `--top 2`: exit 0, exactly
  two lines matching `LINE`, ids end `.test_c` then `.test_a`, seconds ≥ sleeps.
- [ ] Mutant `reversed-sort`: `reverse=True` → `reverse=False` (prints b, a).

### AC-02
- [ ] Production: stderr summary `ran N tests in X.XXs; F failed, E errors` and one `FAIL: <id>` / `ERROR: <id>` line
  each; `return 0 if result.wasSuccessful() else 1`.
- [ ] Test `tests/test_slow_tests_ac02.py`: pass/fail/error fixture: exit 1, three timing lines, stderr holds both ids.
- [ ] Mutant `always-zero`: the return becomes `return 0`.

### AC-03
- [ ] Production: `--top` parsed by a `positive` type function raising `argparse.ArgumentTypeError` for `< 1` (argparse
  exits 2 before discovery).
- [ ] Test `tests/test_slow_tests_ac03.py`: `--top 5` → three lines, exit 0; each of `0`, `-1`, `x` on a fresh folder
  → exit 2, stdout empty, no marker file.
- [ ] Mutant `no-positive-check`: the `< 1` refusal is removed (any int taken).

Not structural (one standalone tool under `tools/`, no layer, schema or ADR touched): no architecture-reviewer.

## Current state
Normalize done (pause f2a341a1511e approved; `h ticket sync` not run, see WF-171; `h ticket validate` exit 0).
RED: `h trace --expect red` exit 0, all failures assertions; tdd-reviewer RED READY (its stderr suggestion for AC-02,
`test_pass` absent from stderr, taken). GREEN: AC-01 064cb1b, AC-02 774e274, AC-03 acf1baa, each first attempt.
Gates, all on head acf1baa:
- G0 `h trace WF-169` exit 0; G0-scope `h scopecheck` exit 0, no violations (5 files, all in scope).
- G0b `h gate g0b` GREEN: tests 757 OK (skipped 34) in 3068.6 s; selftest 471 OK.
- G1: `[runtime]` not configured, so no probe; every AC is `pin+mutant`. Mutants saved in `mutants/`
  (`WF-169-AC-01-reversed-sort`, `-AC-02-always-zero`, `-AC-03-no-positive-check`), each `h mutant` result `killed`
  (`--test` takes the file path, `tests/test_slow_tests_ac0N.py`; a module name gives `baseline_red`).
  runtime-evaluator PASS; `verdict require --phase g1` exit 0; evaluator_verdict signal 0749d9e87100.
- G2: tdd-reviewer final READY (deletion question answered: every AC-carrying line is killed by a tagged test);
  no architecture or security reviewer (one stdlib script under `tools/`, not structural, no sensitive surface);
  `verdict require --phase g2` exit 0; `h gate full WF-169` G2: GREEN.

- Close: routing pause bab9dcf32ebc (A), WF-173 filed; rebased on origin/main 9fed02b; `h audit` exit 0; PR #170 opened
  at 4492efa; `in_review`.
- PR review (lenses, gpt-6.1-sol, `CODEX_HOME=/Users/mikigabriel/.codex-review`): review 6484436197 on 4492efa, 2 findings,
  both FU-3. F-01 (major, correctness, requirements+regression): discovery ran before the stdout redirect: fixed
  add8fb8. F-02 (major, test_gap, test-coverage): no import-time print fixture: fixed c1d6d2d. Proof: mutant
  `mutants/WF-169-AC-01-discover-outside-redirect.diff` killed. `dispose` exit 0; `final` recorded head c1d6d2d. The
  reviewers saw 4492efa only; the corrections were judged by the implementer, not re-reviewed.
- Merged: PR #170 as 9da6979 (merge pause d3a44d5e52da resolved `merged`); `h review finalize` set `done` and released
  the guard. Memory queue applied (`macos-test-suite-quirks.md`).

## Next steps
1. Chore PR `chore(WF-169): harness signals`: the WF-169 ticket, WF-173, this handoff, the four mutant diffs,
   `evidence/WF-169/` and `work/signals/signals.jsonl`. Nothing else is open on WF-169.

## Follow-ups
Confirmed at routing pause bab9dcf32ebc (option A); follow_up signals emitted (no tracker issue owns these: grepped `work/tickets/` for NFR-EXP-01,
slow and minutes, and only this ticket is about the suite's time).

| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | ticket scope ("fixing the slow tests is a ticket of its own") | new_ticket: run `tools/slow_tests.py` on `tests/`, then speed up the slowest | WF-173 |
| FU-2 | Impact Analysis known limit (approved out of scope) | bundle_into FU-1: count `setUpClass`/`setUpModule` time if the per-test list does not explain the hour | WF-173 |
| FU-3 | close probe, `evidence/WF-169/import-time-stdout.txt` | fixed in the review batch as F-01 (add8fb8) and F-02 (c1d6d2d) | WF-169 |
| FU-4 | tdd-reviewer final (G2), non-blocking | drop: the defaults are two argparse literals shown by `--help`, the summary line is informational, and the `int()` wrapper only words the refusal | — |

## Agent Outputs

### 2026-12-23T14:01:50+00:00 — tdd-reviewer <!-- agent-json:9376556460 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "Not blocking, but worth fixing before RED. The planned mutant (reverse=True -> reverse=False) is caught: with --top 2 it would print the 0.05 and 0.30 tests instead of 0.60 and 0.30. A different mutant would still pass, though. An implementation that does not sort at all prints the tests in discovery order, which is alphabetical. If the fixture names put the 0.60 test before the 0.30 test alphabetically, that unsorted version passes the test. This applies to the draft handoff, lines 21-24."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "In the Given, fix the fixture names so that discovery order is neither the expected order nor its reverse. Example: test_a sleeps 0.30, test_b sleeps 0.05, test_c sleeps 0.60. Then the expected output is c, a; a reversed sort gives b, a; no sort gives a, b. Assert exactly two stdout lines, each matching ^\\d+\\.\\d{2}s  <id>$.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "Not blocking. The command contract (draft handoff lines 17-18) says stderr names every failing or erroring test, but the AC only has a failing (assert) test. A test that raises an exception, so that unittest records an error rather than a failure, is never exercised. The planned mutant (return 0) is caught by the exit-code assertion."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Optional: add a third fixture test that raises RuntimeError. Assert exit 1, exactly one stdout line per test, and that stderr contains both the failing id and the erroring id.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "The AC has two outcomes: --top larger than the suite lists everything, and a refused --top runs nothing. The pin+mutant line names a mutant for the refusal only. The --top 5 half is a plain pin with no named mutant (Python slicing already handles it). Acceptable, but either split the AC or name a mutant for that half, e.g. refusing top > len(tests).",
        "Hermeticity risk. The When step runs --top 5 first and then the three refusals 'separately' on the same three-test folder. The markers written by the --top 5 run would still be there, so the check 'no marker file exists' would fail for every refusal. Each refusal needs a fresh fixture folder, or the refusals must run, and their marker check be made, before any positive run.",
        "Mutant check. Removing the top < 1 check makes --top 0 run the tests: markers are written, exit is 0. --top -1 runs them and prints 2 lines. Both are caught, provided each refusal is asserted against its own folder. --top x is already refused with exit 2 by argparse type=int, so it does not distinguish the mutant. That is fine, because 0 and -1 do."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Then: for each of --top 0, -1 and x, run against a newly built fixture folder: exit 2, stdout == '', and no marker in that folder. Run --top 5 against its own folder: exit 0, exactly 3 lines. Fixture tests write their marker next to their own __file__ (inside the temp folder), so no path needs to be passed in.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "The ticket file has only AC-01 and AC-02. AC-03 and the tighter Given/Then wording exist only in the draft handoff (work/handoffs/harness/WF-169-slow-tests.md:20-41). The final traceability check maps tags to the declared ACs, so the ticket's ACs must be updated to match the approved draft when normalize writes them.",
      "suggested_name": "n/a (spec sync at approval)",
      "target": "work/tickets/WF-169.md:21-34"
    },
    {
      "blocking": false,
      "missing": "The fixture folder must be built under tempfile.mkdtemp, never under tests/. Otherwise the real `unittest discover -s tests` in the full gate (.harness/config.toml:40) would collect the made-up sleeping and failing tests. Fixture module names must also not start with a name that collides with a real test module.",
      "suggested_name": "slow_tests_support.Case.fixture_folder",
      "target": "tests/slow_tests_support.py (planned)"
    },
    {
      "blocking": false,
      "missing": "The contract requires that stdout holds nothing but the timing lines (handoff line 17), yet the tests run in process. The tests therefore need a fixture test that prints to stdout, plus an assertion that the script's stdout is still exactly the timing lines. Without that, an in-process run that leaks the tests' own print output into stdout goes unnoticed. This can be folded into AC-01 or AC-02.",
      "suggested_name": "test_stdout_holds_only_timing_lines_when_a_test_prints",
      "target": "tools/slow_tests.py (planned)"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned in tests/slow_tests_support.py, which is inside allowed_paths. Follow tests/run_capture_support.py:18-19 and :58-64 (temp dir with addCleanup, sys.executable subprocess). It is created in RED, so it does not block the plan.",
      "requirement": "Shared fixture-folder builder (sleeping, failing and marker-writing tests) and a subprocess runner for tools/slow_tests.py",
      "status": "MISSING"
    },
    {
      "notes": "allowed_paths tests/test_slow_tests_ac*.py with one module per AC; tag format @ac(WF-169:AC-NN) per .harness/config.toml:31.",
      "requirement": "One test module per AC so that `[ac] run` (.harness/config.toml:33) keeps per-AC GREEN traces separate",
      "status": "EXISTS"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md:1-6 lists no items, so no ids are owed. The grep for the new identifier and the generated-docs check are recorded (handoff lines 48-53). The 51-58 min measurement is background context (WF-163 handoff work/handoffs/harness/WF-163-run-capture.md:70,666), not AC evidence, so no evidence/WF-169/ path is required.",
      "requirement": "Scope sweep ids",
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

### 2026-12-23T14:07:00+00:00 — tdd-reviewer <!-- agent-json:da1990d90a -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Not a blocking helper defect, just a weak assertion. stderr is checked only for the failing and erroring ids being present. An implementation that writes every test id to stderr, for example verbose per-test lines or the fixture output redirected there, would also pass. The planned mutant (always exit 0) is still caught by the exit-code assertion at :16. If you want stderr to name only the failures, you could also assert that test_fixture.Fixture.test_pass is absent from stderr. The AC does not require this.",
      "suggested_name": "test_failure_and_error_reported (add assertNotIn(test_id('test_pass'), done.stderr))",
      "target": "tests/test_slow_tests_ac02.py:19-20"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/slow_tests_support.py:31-43. Fixtures go under tempfile.mkdtemp with addCleanup (:34-35), never under tests/. The script runs with sys.executable and timeout 60 (:43). Nothing named test_fixture* exists in the repo, so the fixture module name cannot clash on the script's sys.path (tools/ first). The file is not named test*.py, so discovery does not collect it. The module-level function test_id (:24) is a plain function, and unittest collects only TestCase methods. Case has no test methods, so importing it into each module adds 0 tests.",
      "requirement": "Fixture-folder builder and subprocess runner",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_slow_tests_ac01.py:11, ac02.py:11 and ac03.py:13,21 each carry only their own @ac(WF-169:AC-NN), which matches .harness/config.toml:31. [ac] run (config.toml:33) does cd tests/ before running, so the `from slow_tests_support import` lines resolve. That is the same pattern as bench_support.",
      "requirement": "One test file per AC with the namespaced tag",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "notes_checked": [
    "Output parsing: timing_lines (slow_tests_support.py:45-52) requires every stdout line to fully match ^(\\d+\\.\\d{2})s  (\\S+)$. That is a strict regex per line, not a split on a separator that can occur in the data. Empty stdout gives [], and the exact list or length assertions catch it (ac01.py:19, ac02.py:18, ac03.py:17).",
    "AC-01 can tell the expected result apart from the wrong ones. Fixture sleeps are a=0.30, b=0.05, c=0.60, so no sort gives a,b and a reversed sort gives b,a. Only a correct sort gives c,a. List equality at ac01.py:19 also pins exactly two lines. The seconds floors at :20-21 hold under .2f rounding: float('0.30') >= 0.30, and time.sleep sleeps at least the requested time.",
    "Negative claims are seen from outside the script. 'Prints do not reach stdout' is checked on the subprocess's captured stdout (ac01.py:17-18). 'No test ran' is checked through marker files on disk, which each fixture writes next to its own __file__ (ac03.py:7,29).",
    "AC-03 hermeticity: each refusal gets a fresh folder inside its subTest (ac03.py:24), so the --top 5 markers cannot spoil the refusal checks. The --top 5 run also builds its own folder (:14).",
    "AC-03 refusal is not vacuous. A missing script also exits 2, but the stderr check for '--top' at ac03.py:28 makes RED fail for the right reason. A real argparse refusal ('argument --top: ...') passes it. argparse takes '--top -1' as a value, because the parser defines no options that look like negative numbers. The no-positive-check mutant therefore runs the tests and exits 0 for both 0 and -1, which ac03.py:26 and :29 catch.",
    "RED failure reasons match the missing behaviour: the script is absent, so exits are 2 where 0 or 1 is expected, and '--top' is not in stderr. No import, fixture or collection errors."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-23T17:09:14+00:00 — runtime-evaluator <!-- agent-json:129be209c8 -->
```json
{
  "ac_results": [
    {
      "ac": "AC-01",
      "evidence": [
        {
          "cmd": "python3 .harness/bin/h trace WF-169 --ac AC-01",
          "observed": "exit 0; ok: true; run_exit 0; 'Ran 1 test in 1.015s / OK' (tests/test_slow_tests_ac01.py:11)",
          "source": "test"
        },
        {
          "cmd": "python3 .harness/bin/h mutant WF-169 --ac AC-01 --diff work/handoffs/harness/mutants/WF-169-AC-01-reversed-sort.diff --test tests/test_slow_tests_ac01.py",
          "observed": "result: killed; head acf1baaebb39ece75a22d651234def29274c5eeb; baseline rc 0 OK; mutant rc 1, tail: '+ [test_fixture.Fixture.test_c, test_fixture.Fixture.test_a]' expected vs stdout '0.05s  test_fixture.Fixture.test_b / 0.31s  test_fixture.Fixture.test_a', 'FAILED (failures=1)'",
          "source": "mutant"
        }
      ],
      "negative_probe": {
        "branch": "sort order reversed",
        "cmd": "python3 .harness/bin/h mutant WF-169 --ac AC-01 --diff work/handoffs/harness/mutants/WF-169-AC-01-reversed-sort.diff --test tests/test_slow_tests_ac01.py",
        "observed": "killed: with sorted(..., reverse=False) the pin fails on order (test_b, test_a listed instead of test_c, test_a)"
      },
      "note": "The mutant changes only the sort direction (tools/slow_tests.py:56), which is exactly the property the AC states. The pin runs the script as a subprocess and also asserts the tests' own prints do not reach stdout.",
      "route": "pin+mutant",
      "status": "pass"
    },
    {
      "ac": "AC-02",
      "evidence": [
        {
          "cmd": "python3 .harness/bin/h trace WF-169 --ac AC-02",
          "observed": "exit 0; ok: true; run_exit 0; 'Ran 1 test in 0.044s / OK' (tests/test_slow_tests_ac02.py:11)",
          "source": "test"
        },
        {
          "cmd": "python3 .harness/bin/h mutant WF-169 --ac AC-02 --diff work/handoffs/harness/mutants/WF-169-AC-02-always-zero.diff --test tests/test_slow_tests_ac02.py",
          "observed": "result: killed; head acf1baaebb39ece75a22d651234def29274c5eeb; baseline rc 0 OK; mutant rc 1, tail: 'AssertionError: 0 != 1 : ran 3 tests in 0.00s; 1 failed, 1 errors / FAIL: test_fixture.Fixture.test_fail / ERROR: test_fixture.Fixture.test_error', 'FAILED (failures=1)'",
          "source": "mutant"
        }
      ],
      "negative_probe": {
        "branch": "exit code always 0",
        "cmd": "python3 .harness/bin/h mutant WF-169 --ac AC-02 --diff work/handoffs/harness/mutants/WF-169-AC-02-always-zero.diff --test tests/test_slow_tests_ac02.py",
        "observed": "killed: with 'return 0' the pin fails on exit code 0 != 1. The mutant tail also shows stderr naming the failing and erroring ids"
      },
      "note": "The mutant replaces only the final return (tools/slow_tests.py:64), which is the AC's 'exits 1' property.",
      "route": "pin+mutant",
      "status": "pass"
    },
    {
      "ac": "AC-03",
      "evidence": [
        {
          "cmd": "python3 .harness/bin/h trace WF-169 --ac AC-03",
          "observed": "exit 0; ok: true; run_exit 0; 'Ran 2 tests in 0.165s / OK' (tests/test_slow_tests_ac03.py:13 and :21)",
          "source": "test"
        },
        {
          "cmd": "python3 .harness/bin/h mutant WF-169 --ac AC-03 --diff work/handoffs/harness/mutants/WF-169-AC-03-no-positive-check.diff --test tests/test_slow_tests_ac03.py",
          "observed": "result: killed; head acf1baaebb39ece75a22d651234def29274c5eeb; baseline rc 0 'Ran 2 tests / OK'; mutant rc 1, tail: 'test_bad_top_refused_before_any_test_runs ... AssertionError: 0 != 2 : ran 3 tests in 0.00s; 0 failed, 0 errors', 'FAILED (failures=2)'",
          "source": "mutant"
        }
      ],
      "negative_probe": {
        "branch": "non-positive --top accepted",
        "cmd": "python3 .harness/bin/h mutant WF-169 --ac AC-03 --diff work/handoffs/harness/mutants/WF-169-AC-03-no-positive-check.diff --test tests/test_slow_tests_ac03.py",
        "observed": "killed: without the `value < 1` check, --top 0 and --top -1 run the suite and exit 0 (2 subtest failures)"
      },
      "note": "The mutant removes only the positive check in positive() (tools/slow_tests.py:41-42). '--top x' is still refused by int(), so it is not covered by this mutant. That fits the AC's stated proof, which is removing the positive-integer check.",
      "route": "pin+mutant",
      "status": "pass"
    }
  ],
  "findings": [],
  "probes_run": [],
  "ticket": "WF-169",
  "uncertain": [
    "[runtime] is not configured, so no probe exists and probes_run is empty by design (every route is pin+mutant). The pins run tools/slow_tests.py as a subprocess against fixture folders. I did not run the script against the repository's real tests/ suite.",
    "The AC-03 mutant only exercises the 0 and -1 refusals. The 'x' refusal relies on int() raising ValueError, which this mutant does not break. The pin does assert all three cases at baseline."
  ],
  "verdict": "PASS"
}
```

### 2026-12-23T17:10:15+00:00 — tdd-reviewer <!-- agent-json:877f9e3d01 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "no test runs without --top or without --start-dir, so changing either default leaves every test green. The ticket states both defaults (work/tickets/WF-169.md:22), but no AC asserts them.",
      "suggested_name": "test_default_top_is_twenty",
      "target": "tools/slow_tests.py:48-49 (defaults --top 20, --start-dir tests)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_slow_tests_ac02.py:10 and every other test stay green without tools/slow_tests.py:58-60. The ticket preamble says stderr holds a summary (WF-169.md:25), but no AC Then-step asserts it.",
      "suggested_name": "test_stderr_carries_run_summary",
      "target": "tools/slow_tests.py:58-60 (stderr summary line)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive but the behaviour stays the same: if the try/except is removed, argparse still turns the ValueError from int('x') into exit 2 with '--top' in the message, so tests/test_slow_tests_ac03.py:22-29 stays green. Only the wording of the message changes. Informational.",
      "suggested_name": null,
      "target": "tools/slow_tests.py:37-40 (ValueError -> ArgumentTypeError)"
    }
  ],
  "deletion_analysis": {
    "rows": [
      {
        "impl": "tools/slow_tests.py:56 sorted(..., reverse=True)",
        "killed_by": "tests/test_slow_tests_ac01.py:19 (order [test_c, test_a]). The reversed-sort mutant is reported killed."
      },
      {
        "impl": "tools/slow_tests.py:56 [:args.top]",
        "killed_by": "tests/test_slow_tests_ac01.py:19 (exactly 2 of 3 ids)"
      },
      {
        "impl": "tools/slow_tests.py:54 redirect_stdout(sys.stderr)",
        "killed_by": "tests/test_slow_tests_ac01.py:17 (assertNotIn 'noise') and :18 (timing_lines rejects any line that is not a timing line)"
      },
      {
        "impl": "tools/slow_tests.py:26-32 startTest/stopTest timing",
        "killed_by": "tests/test_slow_tests_ac01.py:19-21. Without the reset at :28 the times grow with run order, so the list comes out c, b and the test fails. Without :31 stdout is empty."
      },
      {
        "impl": "tools/slow_tests.py:61-63 FAIL/ERROR ids on stderr",
        "killed_by": "tests/test_slow_tests_ac02.py:19-20. Nothing else writes the test ids to stderr: TimingResult prints nothing and the fixtures print nothing."
      },
      {
        "impl": "tools/slow_tests.py:64 exit code",
        "killed_by": "tests/test_slow_tests_ac02.py:16 (==1) and tests/test_slow_tests_ac01.py:16 (==0). The always-zero mutant is reported killed."
      },
      {
        "impl": "tools/slow_tests.py:41-42 value < 1 refusal",
        "killed_by": "tests/test_slow_tests_ac03.py:26 (exit 2 for '0' and '-1'). Without the check, '0' exits 0 and '-1' runs the tests, which writes marker files (:29). Changing the check to value < 0 still fails on '0'. The no-positive-check mutant is reported killed."
      },
      {
        "impl": "tools/slow_tests.py:50-52 parse before discover/run",
        "killed_by": "tests/test_slow_tests_ac03.py:29. The marker files are written by the fixtures beside their module, an observation from outside the script."
      },
      {
        "impl": "tools/slow_tests.py:52 top_level_dir=args.start_dir",
        "killed_by": "no test (equivalent): when top_level_dir is None, discover uses start_dir, so the ids are unchanged"
      }
    ],
    "summary": "Every line that carries an AC fails at least one tagged test when it is deleted or inverted. Each test file carries one AC's tags (ac01, ac02 and ac03 respectively). No coverage floor is declared in AGENTS.md. tools/module_view.py --check scans only template/.harness/tests (tools/module_view.py:40) and a static REPO_TREE, so the new files do not make it stale."
  },
  "files": [
    "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-169/tools/slow_tests.py",
    "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-169/tests/slow_tests_support.py",
    "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-169/tests/test_slow_tests_ac01.py",
    "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-169/tests/test_slow_tests_ac02.py",
    "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-169/tests/test_slow_tests_ac03.py"
  ],
  "infrastructure": [
    {
      "notes": "tests/slow_tests_support.py:29-52. The name does not match test*.py, so discover does not collect it. Folders are built under mkdtemp and removed with addCleanup. Stdout is parsed line by line against an anchored regex (LINE at :21), and every line must match.",
      "requirement": "fixture folder builder and subprocess runner",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": "I could not run git in this context, so I read the five changed files from the working tree instead of from git diff origin/main...HEAD.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
### What went well
- Every AC went green on its first attempt; the plan-mode and RED reviews moved the test design before any code
  (fixture order neither sorted nor reversed, prints in the fixtures, a fresh folder per refusal).
- The pin+mutant route fitted a command-line tool with no `[runtime]`: three mutants, three kills.

### What went wrong
- The first `h mutant` calls passed `--test` a module name and got `baseline_red` (ImportError), not a kill.
- The AC-03 refusal test could pass on a missing script (it also exits 2); RED review did not catch it, the
  stderr `--top` check was added by hand.
- G0b and the full gate each took about an hour (the very problem this ticket measures); two runs chained with
  `| tail` hit the 600 s foreground limit and went to the background.
- The close probe found import-time output reaching stdout (FU-3): the stated contract ("stdout holds nothing else")
  was wider than the ACs, and no AC pinned the discovery step.

### Root causes
- `h mutant --test` takes a file path under this repo's flat `tests/` layout; nothing in the error says so.
- An exit-code check alone cannot tell a refusal from a crash: a negative test needs a positive marker of the path.
- Contract sentences in the AC preamble that no Then-step states are not tested; the plan reviewer reads the ACs.

### Memory queue
- `macos-test-suite-quirks.md` (existing): already holds the `h mutant --test` file-path gotcha; add that a refusal
  test asserting only exit 2 passes when the script is missing, so also assert the refusal's stderr names the option.

### Follow-ups
See the Follow-ups table (FU-1 to FU-4).
