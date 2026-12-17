# G0b red on this machine: not caused by WF-155

`h gate g0b WF-155` (macOS, case-insensitive filesystem): `Ran 710 tests, FAILED (failures=3, errors=344, skipped=34)`; area[1] (`selftest`) OK, 471 tests.
Log: g0b-area0.log (full run of area 0).

1. errors=344: `tests/bench_ab_support.py::make_repo` makes a branch named `head` after the HEAD file exists;
   `git switch -qc badinstall` then fails: `warning: refname 'HEAD' is ambiguous. fatal: ambiguous object name: 'HEAD'`
   (exit 128). Reproduction: git-head-ambiguous-repro.py. The same single test
   (`test_bench_ab_ac03.Refused.test_an_empty_suite`) fails identically on a clean worktree of `origin/main`
   (`Ran 1 test ... FAILED (errors=1)`).
2. failures=3: `test_module_view` (`LICENSE is tracked but not in REPO_TREE`), already on main since the MIT licence (#154); known, out of scope.
No new WF-155 test appears in the log's failures; the three WF-155 files pass on their own (`h trace WF-155` exit 0).

## Second run, after the review fixes (head af9ec08/99e421a)
`h gate g0b WF-155`: `Ran 713 tests, FAILED (failures=3, errors=343, skipped=34)`; selftest OK. Same causes (g0b-rerun-after-fixes.log).
`h gate full WF-155` then exits 2: "G2 runs only on a green base: the last G0b run was red". The refusal cannot be overridden by the agent.
Even on Linux the `module_view --check` part of the full gate fails on main (LICENSE not in REPO_TREE).
