# WF-158: Tests: the commit tests do not need /proc or an unresolved temp path, so they run on macOS

## Consumer Summary
<!-- filled at /ticket-close -->

## Context
Six tests of `tests/test_bench_commit_ac01.py` fail on macOS and pass on Linux. Found by WF-156's G0b once its `head` fix removed the 344 errors that hid them. Branch `fix/158-commit-tests-macos` is **stacked on `fix/156-fixture-branch-name`** (human decision, pause a96f70ba29e9, option A): on main the same tests error earlier on the `head` clash, so neither cause can show RED there, and both tickets edit `tests/bench_commit_support.py` and `tests/test_bench_commit_ac01.py`. Merge WF-156 first, then rebase this branch on main.

## Diagnosis (bug ticket)
1. Reproduce (on the stacked branch, macOS): `cd tests && PYTHONPATH="$PWD/../bin:$PWD/.." python3 -m unittest -q test_bench_commit_ac01` → 6 failures, 0 errors (`evidence/WF-158/stacked-commit-ac01-macos.log`). On main the same command gives 22 errors (`evidence/WF-158/main-commit-ac01-macos.log`: `git switch -qc badinstall` exits 128, the `head` clash).
2. Smallest inputs: `ItsProcesses.test_no_credential_no_question_and_no_input` (`'/proc/self/fd/0' != '/dev/null'`) and `ThePr.test_what_gh_is_asked`, any one URL row (`'/private/var/…/repo' != '/var/…/repo'`).
3. Hypotheses:
   - H1 the fake tool's `os.path.realpath('/proc/self/fd/0')` (`tests/bench_commit_support.py:44`) means nothing on macOS: no `/proc`, so realpath returns the path unchanged. Ruled out if `ls /proc` exists. Confirmed: the logged value is the literal `/proc/self/fd/0`.
   - H2 the code under test gives the child the wrong stdin on macOS. Ruled out if the child gets `/dev/null` on macOS: `bench/publish.py` passes `stdin=subprocess.DEVNULL`; the log line is the only thing that is wrong.
   - H3 the temp folder is behind a symlink (`/var` → `/private/var`), the fake's `os.getcwd()` is resolved, the test's `str(w.repo)` is not. Confirmed: the two strings differ only by the `/private` prefix.
   - H4 `gh` really runs in another folder on macOS. Ruled out: the two paths name the same directory.
4. AC-01 and AC-02 are the regression tests for H1 and H3.

## Impact Analysis
- Touches: `tests/bench_commit_support.py` (the `stdin` field of the fake tools' log line, `TOLD`), `tests/test_bench_commit_ac01.py` (one assertion in `test_what_gh_is_asked`, plus its tag), two new test files. `bench/` unchanged; Linux behaviour unchanged.
- Riskiest: the log line's `stdin` value is read by only `test_no_credential_no_question_and_no_input` (`grep '"stdin"' tests/`), so the change cannot move another test. The fake runs as a child on the world's own `PATH`.
- Dependency manifest:
  | Dependency | Kind | Declared in | Present? | Action |
  |---|---|---|---|---|
  | WF-156 (the `head` → `TIP` rename, same two files) | Internal code, unmerged | none (found at load) | on `fix/156-fixture-branch-name`, not on main | proceed, stacked (human decision, pause a96f70ba29e9) |

### Scope sweep (`.harness/checklists/scope-sweep.md` has no items)
- New public identifier: none (the log value stays `"/dev/null"` for `/dev/null`).
- `grep '"stdin"' tests/` → one reader (`test_bench_commit_ac01.py:167`); `grep '\["cwd"\]' tests/` → one reader (`:124`).
- No contract change.

## Progress
- [x] Ticket written and validated; diagnosis above.
- [x] tdd-reviewer plan (2 passes, READY), approved A (pause a3c4e467333e), tdd-reviewer RED (2 passes, READY; pass 1 caught `input=` with `stdin=PIPE`).
- [x] RED on macOS: 5 assertion failures in the new file, 6 in test_bench_commit_ac01 (`evidence/WF-158/red-ac01-new-file-macos.log`, `red-ac01-macos.log`).
- [x] GREEN: AC-01 `064328f` (TOLD logs stdin by os.fstat/os.stat; `closed` on OSError; fstat before any open()), AC-02 `70468ae` (`Path.resolve()` on both sides).
- [x] G0 green; G0-scope green against `--base fix/156-fixture-branch-name` (against origin/main it lists WF-156's files: the stack).
- [x] Mutants: AC-02 `h mutant ... --test tests/test_bench_commit_ac01.py` -> killed (fails at the folder comparison). AC-01: `h mutant` REFUSES a mutant in `tests/` support ("a mutant never edits test code"), so M1 (stdin = constant '/dev/null') was run by hand: 4 failures, tree clean after (`mutants/WF-158-AC-01-constant-stdin.diff`). M2 (/proc back) is the pin.
- [x] G0b on the stack, macOS: RED, 686 tests, 3 failures, all `LICENSE` not in `REPO_TREE` (WF-157); the 6 commit failures and the 344 `head` errors are gone; selftest OK (`evidence/WF-158/g0b-stacked.out`).
- [ ] G2: stopped here until WF-157 and WF-156 merge.

## Current state
- MERGED in PR #155 (combined with WF-156, WF-157, WF-158; no separate PR; per-ticket G2 not run, the full gate ran on the combined tree on macOS: 687 tests OK). The ticket is `paused` in the state; the human sets it `done`.
- Blockers: STOPPED AT G2: G0b red on macOS for LICENSE x3 only (WF-157). `h gate full` refuses until it is green. WF-155 and WF-156 are `paused`; they resume at G2 after WF-157 and WF-158 merge.
- Decisions: stacked on the WF-156 branch (pause a96f70ba29e9, A).

## Plan (by AC; every file is inside allowed_paths; not structural: no architecture-reviewer)
tdd-reviewer plan pass 1: NEEDS_REVISION (mutants could not reach the tagged tests); revised below.
- AC-01: `TOLD` logs `'stdin'` from `os.path.samestat(os.fstat(0), os.stat(os.devnull))` (`'/dev/null'`, else `'not /dev/null'`), guarded: on `OSError` (fd 0 closed) log `'closed'`. If samestat does not hold on macOS devfs, compare `S_ISCHR` plus `st_rdev`; never a `/proc` or `/dev/fd` path. New test `tests/test_bench_commit_stdin_ac01.py` (only `@ac(WF-158:AC-01)`; no `head` ref): in a `commit_world`, run `w.tmp/'shim'/'git'` and `w.gh`, each once with `stdin=DEVNULL` and once with a pipe; assert exactly two new records per fake (row count), the DEVNULL one logs `/dev/null`, the pipe one does not; pin: `TOLD` has no `/proc`. Mutants (on `TOLD`): M1 the stdin field becomes the constant `'/dev/null'` (behavioural half fails on both systems); M2 `os.path.realpath('/proc/self/fd/0')` put back (the pin fails on both, the behaviour on macOS). Extra WF-110 regression check, not AC-01's proof: `bench/publish.py:93` `DEVNULL` -> `PIPE` makes `test_no_credential_no_question_and_no_input` fail.
- AC-02: in `test_what_gh_is_asked` compare `Path(record['cwd']).resolve()` with `w.repo.resolve()`; tag the test also `@ac(WF-158:AC-02)`. Mutant: `bench/publish.py` `gh pr create` call `root=git.root` -> `root=git.root.parent` (every git call still succeeds, so the test fails at the folder comparison, not at the exit-code line). RED for AC-02 is taken on macOS (recorded in the handoff); on Linux the test passes before the fix. The AC-02 trace runs all of `test_bench_commit_ac01.py` (~3 min), including the stdin test: AC-01 GREEN comes first.
- Pass 2: READY. Non-blocking, folded in: a third row of the AC-01 test starts each fake with fd 0 closed (`preexec_fn` closing 0) and asserts `'closed'`, so the `OSError` guard is not deletion-insensitive; the macOS RED log of AC-02 goes to `evidence/WF-158/` with the OS named.
- Order: RED both, GREEN AC-01, AC-02.
- Follow-up (not scope): other `/proc` readers: `tests/test_bench_bad_ac01.py:55`, `tests/test_bench_budget_ac01.py:301`.

## Do-NOT-redo
- Branching WF-158 from main: its tests error on macOS before their own cause (`evidence/WF-158/main-commit-ac01-macos.log`).

## Next steps
1. G0b result, then (if red only for WF-157's LICENSE) stop at G2 like WF-156; after WF-156 and WF-157 merge: rebase on main, `h gate g0b WF-158`, `/gate WF-158`, `/ticket-close`, `/ticket-pr-review`.

## Resume with
- `/ticket-run WF-158`

## Environment & constraints
- Test: `python3 -m unittest discover -s tests -q` · allowed_paths: see the ticket · the WF-156 scan (`tests/test_bench_fixture_ac03.py`) reads `tests/test_bench_*.py`: no new file may name `head` as a git ref.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | tdd-reviewer | other /proc readers: `tests/test_bench_bad_ac01.py:55`, `tests/test_bench_budget_ac01.py:301` | to decide at close |
| FU-2 | G1 prep | `h mutant` refuses test-support mutants, so a `pin+mutant` AC whose code under test is test support cannot be proven by it (AC-01 here, and WF-156's AC-01/02) | to decide at close |

## Agent Outputs
<!-- appended by the SubagentStop hook -->

### 2026-12-16T18:54:50+00:00 — tdd-reviewer <!-- agent-json:2424c40d93 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The named mutant cannot reach the test that carries the AC-01 tag. The plan's mutant is bench/publish.py:93 stdin DEVNULL -> PIPE. That mutant is seen only by ItsProcesses.test_no_credential_no_question_and_no_input (tests/test_bench_commit_ac01.py:154-167), which is tagged WF-110:AC-01 and sits in the file that will carry WF-158:AC-02. The new AC-01 file (tests/test_bench_commit_stdin_ac01.py) starts the fake git itself with DEVNULL and with a pipe, so it never goes through publish.py and passes whatever publish.py does. The AC-01 trace therefore cannot show this mutant.",
        "The RED is honest on both systems only because of the pin. On Linux the behavioural half passes before the fix: realpath('/proc/self/fd/0') gives '/dev/null' for DEVNULL and 'pipe:[n]' for a pipe, so the two lines differ and the first is /dev/null. Only the static pin 'TOLD has no /proc' fails on Linux. On macOS both halves fail, because both lines log the literal '/proc/self/fd/0'. This is acceptable, but the pin must stay in the AC-01 file and must not be dropped at GREEN.",
        "The Then-step says 'the fake tools' and 'each reports'. The plan runs only the fake git. The fake gh (w.gh, built from the same TOLD at tests/bench_commit_support.py:111) should be started the same two ways."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Name a mutant on the code the AC-01 test observes, i.e. TOLD's stdin field in tests/bench_commit_support.py: (M1) replace the stdin expression with the constant '/dev/null'. The behavioural test must fail because the DEVNULL line and the pipe line are equal, on both systems. (M2) Put back os.path.realpath('/proc/self/fd/0'). The pin fails on both systems and the behavioural half also fails on macOS. Keep the publish.py:93 DEVNULL->PIPE mutant as an extra check that test_no_credential_no_question_and_no_input still asserts something. Record it as a WF-110 regression check, not as AC-01's proof. In the new test, assert exactly two new log records per fake (an explicit row count from tool_records). Run both w.tmp/'shim'/'git' and w.gh, each once with stdin=DEVNULL and once with stdin=PIPE.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "The named mutant fails the test before it reaches the assertion under proof. publish.py runs every git call through _call with cwd=root and no -C (bench/publish.py:93 and :183). Changing cwd=root to another folder at :93 sends every git call there as well. The command exits non-zero, and test_what_gh_is_asked fails at tests/test_bench_commit_ac01.py:114 ((code, err) == (0, '')), not at :124. That shows nothing about the cwd comparison: a test that dropped the :124 line would still be red under this mutant.",
        "RED can be seen only on macOS (stacked-commit-ac01-macos.log:15-81, five rows failing at :124 with the /private prefix). On Linux the test passes before the fix, so `h trace WF-158 --expect red` for AC-02 is not red there. Take the RED trace on macOS and record which OS it ran on. If a Linux-observable RED is wanted, add a pin in a separate file tagged only WF-158:AC-02 (for example, the cwd assertion in test_what_gh_is_asked resolves both sides).",
        "`[ac] run` runs whole files (.harness/config.toml:33). The AC-02 trace runs all 17 tests of tests/test_bench_commit_ac01.py (about 178 s), including test_no_credential_no_question_and_no_input, which stays red on macOS until AC-01 is GREEN. The planned order (AC-01 first) is therefore required, not just preferred."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Mutant: only gh is run in another folder. At bench/publish.py:227, change `_call(create, root=git.root, ...)` to `root=git.root.parent` (or a subfolder of the repo). Every git call still succeeds, so the test reaches :124 and must fail there on both systems. Compare `Path(record['cwd']).resolve()` with `w.repo.resolve()`, and resolve both sides, as the AC says.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "The AC-01 mutant (bench/publish.py:93 DEVNULL->PIPE) is not observable by any test carrying @ac(WF-158:AC-01). Name a mutant in TOLD's stdin expression (tests/bench_commit_support.py:44): a constant '/dev/null' that the DEVNULL-vs-pipe test must fail on.",
      "suggested_name": "test_the_fakes_tell_dev_null_from_a_pipe",
      "target": "tests/test_bench_commit_stdin_ac01.py (planned)"
    },
    {
      "blocking": true,
      "missing": "The AC-02 mutant (cwd at bench/publish.py:93) breaks every git call and fails the test at :114 before the cwd assertion at :124. Use a gh-only mutant at bench/publish.py:227 (root=git.root.parent).",
      "suggested_name": "test_what_gh_is_asked",
      "target": "tests/test_bench_commit_ac01.py::ThePr.test_what_gh_is_asked"
    },
    {
      "blocking": false,
      "missing": "GREEN trap: os.fstat(0) raises OSError when the child's fd 0 is closed. TOLD runs in every fake git that ab.main and publish start (through finished() in many test files). A runner started with fd 0 closed would crash every fake git and turn a one-field fix into dozens of failures. Guard it: on OSError, log 'closed'.",
      "suggested_name": "test_the_fakes_tell_dev_null_from_a_pipe",
      "target": "tests/bench_commit_support.py::TOLD"
    },
    {
      "blocking": false,
      "missing": "GREEN trap: os.path.samestat(os.fstat(0), os.stat(os.devnull)) compares st_dev/st_ino. It should hold on macOS devfs, but if it does not, compare stat.S_ISCHR plus st_rdev instead. Do not fall back to any /proc or /dev/fd path, because the pin forbids '/proc'.",
      "suggested_name": "test_the_fakes_tell_dev_null_from_a_pipe",
      "target": "tests/bench_commit_support.py::TOLD"
    },
    {
      "blocking": false,
      "missing": "Constraints on the new file: it carries only @ac(WF-158:AC-01). It names no `head` git ref (the WF-156 scan in tests/test_bench_fixture_ac03.py reads tests/test_bench_*.py). It imports through bench_commit_support, which puts ROOT on sys.path through bench_ab_support, so the [ac] run PYTHONPATH (../bin only) is enough.",
      "suggested_name": "test_told_reads_no_proc",
      "target": "tests/test_bench_commit_stdin_ac01.py (planned)"
    },
    {
      "blocking": false,
      "missing": "Other /proc readers in the bench tests, outside allowed_paths. They are not commit tests, but they are candidates for the same macOS failure. Record them as a follow-up, not as scope.",
      "suggested_name": null,
      "target": "tests/test_bench_bad_ac01.py:55, tests/test_bench_budget_ac01.py:301"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_commit_support.py:79-117; the shim is w.tmp/'shim'/'git', the fake gh is w.gh, records are read with tool_records(w, tool)",
      "requirement": "world with the fake git/gh built from TOLD (commit_world / with_origin)",
      "status": "EXISTS"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md has no items; the grep of the '\"stdin\"' and '[\"cwd\"]' readers in the handoff matches tests/test_bench_commit_ac01.py:124 and :167 (confirmed)",
      "requirement": "scope sweep",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-158/main-commit-ac01-macos.log and stacked-commit-ac01-macos.log both open; the stacked log shows the 6 failures as diagnosed",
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

### 2026-12-16T18:55:42+00:00 — tdd-reviewer <!-- agent-json:a98b680172 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [],
      "notes": "Pass-1 blocking finding answered. Both mutants now act on code the AC-01 test observes: the stdin field of TOLD at tests/bench_commit_support.py:44. M1 (the constant '/dev/null') makes the DEVNULL line and the pipe line read alike, so the behavioural assertion fails on both systems. M2 (put back realpath('/proc/self/fd/0')) fails the pin on both systems and the behaviour on macOS. The fake git (w.tmp/'shim'/'git', :110) and the fake gh (w.gh, :111) are each run both ways. The test asserts an explicit row count of two new records per fake. The test file carries only the WF-158:AC-01 tag. The publish.py:93 DEVNULL->PIPE mutant is recorded as a WF-110 regression check and is not counted as AC-01's proof. The existing reader at tests/test_bench_commit_ac01.py:167 still holds: DEVNULL gives '/dev/null', and the piped hash-object/update-index/commit-tree calls are excluded at :166.",
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [],
      "notes": "Pass-1 blocking finding answered. The mutant now moves only gh: bench/publish.py:227 `_call(create, root=git.root, ...)` becomes `root=git.root.parent`. Every git call still goes through :183 with cwd=self.root and succeeds. The fake gh still prints the PR address. So :114 (exit code), :121-123 (argv) and the rest pass, and the test fails at the folder comparison at :124, with both sides resolved, on both systems. RED shows only on macOS. The plan records this, and the AC-01-first order is stated as required because the AC-02 trace runs the whole of test_bench_commit_ac01.py.",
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
      "missing": "The guard is planned but no test starts a fake with fd 0 closed. At final mode the branch would be deletion-insensitive: removing the guard keeps every test green. Either add a third row to the AC-01 test that starts the fake with fd 0 closed (for example, preexec_fn closing 0) and asserts 'closed', or record it as a deliberately unproven defensive line.",
      "suggested_name": "test_the_fakes_tell_a_closed_stdin",
      "target": "tests/bench_commit_support.py::TOLD (the planned OSError -> 'closed' guard)"
    },
    {
      "blocking": false,
      "missing": "The AC-02 RED is planned for macOS, but no RED log exists yet (the folder holds only main-commit-ac01-macos.log and stacked-commit-ac01-macos.log). When the RED is taken, store the macOS trace output there and name the OS in the handoff.",
      "suggested_name": null,
      "target": "work/handoffs/harness/evidence/WF-158/"
    },
    {
      "blocking": false,
      "missing": "Other /proc readers outside allowed_paths. They are recorded in the plan as a follow-up, which is correct. Carry them into the Follow-ups table at close.",
      "suggested_name": null,
      "target": "tests/test_bench_bad_ac01.py:55, tests/test_bench_budget_ac01.py:301"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_commit_support.py:79-117",
      "requirement": "commit_world / with_origin with the fake git and gh built from TOLD; tool_records for row counts",
      "status": "EXISTS"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md has no items; the reader greps are recorded in the handoff",
      "requirement": "scope sweep",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-158/main-commit-ac01-macos.log and stacked-commit-ac01-macos.log both open",
      "requirement": "evidence cited by the plan",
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

### 2026-12-16T19:13:02+00:00 — tdd-reviewer <!-- agent-json:15db821d4e -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "RED helper defect: the 'pipe' kwargs are {'stdin': subprocess.PIPE, 'input': ''}. subprocess.run raises ValueError('stdin and input arguments may not both be used.') when both are given. RED hides this: in test_the_fakes_tell_dev_null_from_a_pipe the devnull assertion at line 30 fails first in each subTest, so line 31 never runs (red-ac01-new-file-macos.log shows only the devnull failures for that test). Once GREEN makes the devnull row pass, both subTests (git, gh) will error at line 31. That costs a GREEN attempt on a test bug, not on the behaviour. Fix: use {'input': ''} on its own (run then sets stdin=PIPE itself), or {'stdin': subprocess.PIPE} with no input. Check by hand that the pipe row runs before GREEN starts.",
      "suggested_name": "test_the_fakes_tell_dev_null_from_a_pipe",
      "target": "tests/test_bench_commit_stdin_ac01.py:15 (stdin_of, kind 'pipe')"
    },
    {
      "blocking": false,
      "missing": "RED helper risk, non-blocking: preexec_fn=lambda: os.close(0) raises OSError in the child, which surfaces as SubprocessError 'Exception occurred in preexec_fn', if the test runner's own fd 0 is already closed. If fd 0 is closed in the parent, subprocess's own pipes can also land on fd 0. The usual gate runners keep fd 0 open, so this is fringe. Making the close tolerant (ignore EBADF) removes the risk. A Python child started with fd 0 closed does not reopen it (sys.stdin becomes None). CPython closes the script file before it runs the code, so 'closed' can be observed as long as the fake checks fd 0 before any open() in TOLD. Today the log dict at tests/bench_commit_support.py:44 is built before the open() at line 46. GREEN must keep the os.fstat(0) check ahead of every open(), or fd 0 will be reused by the log or plan file and the fake will report a regular file instead of 'closed'.",
      "suggested_name": "test_the_fakes_tell_a_closed_stdin",
      "target": "tests/test_bench_commit_stdin_ac01.py:16 (stdin_of, kind 'closed')"
    },
    {
      "blocking": false,
      "missing": "Ordering note, not a defect: the file carries one tag from this ticket (WF-158:AC-02, line 108). It also holds ItsProcesses.test_no_credential_no_question_and_no_input, which asserts r['stdin'] == '/dev/null' at line 167 and stays red on macOS until AC-01 is GREEN. `[ac] run` runs whole files, so AC-01 has to go GREEN before AC-02. Line 167 also fixes the label: for DEVNULL the fake must log exactly '/dev/null', which matches the new file's line 30. The new file carries only WF-158:AC-01 tags, so there is no cross-AC overlap there. The WF-156 head-ref scan (tests/test_bench_fixture_ac03.py, glob test_bench_*.py) picks up the new file, which has no string constant naming 'head', so it adds no finding. Env ({**w.environ, 'PATH': os.environ['PATH']}) leaves the shim off PATH, so the real git that the fake execs does not log a second record. The per-world tool log plus the before/after slice keeps the exactly-one-row check at line 20 hermetic.",
      "suggested_name": "test_the_fakes_tell_dev_null_from_a_pipe",
      "target": "tests/test_bench_commit_ac01.py:108 and :167"
    }
  ],
  "infrastructure": [
    {
      "notes": "The fake git is at w.tmp/shim/git and the fake gh at w.gh. Both log to w.tool_log.",
      "requirement": "commit_world fakes (TOLD in tests/bench_commit_support.py:35-62) and tool_records (tests/bench_ab_support.py:369)",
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

### 2026-12-16T19:16:52+00:00 — tdd-reviewer <!-- agent-json:798b45388a -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [],
  "infrastructure": [
    {
      "notes": "tests/test_bench_commit_stdin_ac01.py:18-28 (stdin_of) runs the fakes built by tests/bench_commit_support.py:110-111. The real git --version behind the shim exits 0. Records are read back as JSON lines through bench_ab_support.tool_records (tests/bench_ab_support.py:369), and the test asserts exactly one new record per run (line 27), so it is hermetic. The test checks nothing else.",
      "requirement": "fake git and gh started directly with a chosen stdin (DEVNULL, pipe, closed fd 0)",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "notes": "Pass 2 re-check of /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tests/test_bench_commit_stdin_ac01.py. The pass-1 blocking finding is resolved. The pipe row is now {'input': ''} only (line 22), with no conflicting stdin= argument. close_stdin() (lines 11-15) swallows OSError, so an fd 0 that is already closed no longer aborts preexec. No new RED helper defect: (1) the output is parsed as JSON lines, with a row count of exactly 1 per run (line 27); (2) each test builds its own commit_world and counts only the records added after its baseline `before` (lines 21, 26), so it does not depend on file order or on another test's records; (3) the file carries only WF-158:AC-01 tags (lines 33, 41, 48), so a per-AC trace does not pull in AC-02; (4) the failures in /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/work/handoffs/harness/evidence/WF-158/red-ac01-new-file-macos.log (5 failures in 3 tests) are all assertion failures on the missing behaviour: the logged '/proc/self/fd/0' is not '/dev/null' or 'closed', and TOLD still contains '/proc'. None comes from an import, fixture or collection error. (5) The 'no /proc' claim is a source pin on support.TOLD (line 49), which is what the AC's pin+mutant route specifies. Both named mutants are caught: a constant '/dev/null' fails the pipe row at line 38, and putting realpath('/proc/self/fd/0') back fails line 49 and the devnull row on macOS. GREEN caution, as you already noted: CPython opens the script file at startup and may get fd 0, but it closes the file before running it, so when TOLD runs fd 0 is free. TOLD must still call os.fstat(0) before any open() in its body (tests/bench_commit_support.py:46-47). Otherwise the log file or the plan file takes fd 0 and the closed row reads it as a regular file.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
<!-- TODO until /ticket-close -->
