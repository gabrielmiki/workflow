# WF-172: Tests: the bench selftest timeout survives a loaded machine

## Consumer Summary
- Interface: `tests/bench_harness_support.py` gains `SELFTEST_TIMEOUT = 1800` (module constant). `h(repo, *args)` passes `timeout=SELFTEST_TIMEOUT` when `args[0] == "selftest"` and `timeout=300` for every other verb.
- Invariants: `h()` reads `SELFTEST_TIMEOUT` at call time, so a test can patch it (`mock.patch.object(bench_harness_support, "SELFTEST_TIMEOUT", n)`). A hung selftest still raises `subprocess.TimeoutExpired` naming `.harness/bin/h selftest`, after 30 minutes instead of 5.
- Gotchas: the 1800 s is sized from the diagnosis (132 s alone, ~475 s with 12 selftests at once on 18 CPUs); a much heavier fleet could still pass it. Only the selftest verb is widened; a quick verb that hangs still fails at 300 s.
- Tests: `tests/test_bench_selftest_timeout_ac01.py`, `_ac02.py`, `_ac03.py`.
- Follow-ups: FU-1 → WF-176 (`h mutant` refuses a break in a test helper that is the code under test); FU-2 dropped (accepted gap).

## Context
`tests/test_bench_bad_ac01.py::Scratch::test_the_variants_own_tests_and_preflight_pass` (WF-106) runs the installed `h selftest` through `h()` (`tests/bench_harness_support.py:157`), which gives every call `timeout=300`. Under `/fleet` load it timed out twice in WF-170 (`evidence/WF-170/g2-full-run1-timeout.log`, `g0b-run3-timeout.log`); alone it passes (`evidence/WF-170/bench-bad-ac01-alone-pass.log`). Source: FU-1 of WF-170, pause 739402750c05.

### Diagnosis (bug ticket)
Reproduction: `python3 work/handoffs/harness/evidence/WF-172/diag_selftest_wall_time.py <N>` installs N scratch harnesses with `scratch_install` and times `h selftest` in each, N at once, without a timeout (18 CPUs).

| N at once | wall time per selftest | exit codes | evidence |
|---|---|---|---|
| 1 | 132.1 s | 0 | `evidence/WF-172/selftest-alone.log` |
| 6 | 251.6–254.4 s | all 0 | `evidence/WF-172/selftest-6x-concurrent.log` |
| 12 | 462.7–481.1 s | all 0 | `evidence/WF-172/selftest-12x-concurrent.log` |

Smallest failing input: `h(repo, "selftest")` on a scratch install while about 12 selftest-sized loads run at once: it needs ~475 s and `h()` kills it at 300 s with `TimeoutExpired` (the WF-170 traceback).

Hypotheses:
- H1 the selftest's wall time grows with machine load and passes 300 s under fleet load. Rule-out: loaded wall time stays under 300 s. **Confirmed**: 132 → 254 → 475 s, roughly +28 s per extra concurrent selftest.
- H2 the selftest hangs or deadlocks under load. Rule-out: loaded runs finish. **Ruled out**: all 18 loaded runs finished, exit 0.
- H3 the timeout is another call's (`cycle --preflight-only`). Rule-out: the traceback names `selftest`. **Ruled out**: both WF-170 logs name `['…python3.14', '.harness/bin/h', 'selftest']`.
- H4 the install time is counted inside the 300 s. Rule-out: `scratch_install` runs before `h()`, with its own 120 s per step. **Ruled out** by the code (`tests/bench_harness_support.py:117-118`, `:157-160`).
- H5 the selftest really fails under load (a genuine red hidden by the timeout). Rule-out: loaded runs exit 0. **Ruled out**: all exit 0.

Choice: a longer timeout for the selftest call only (`SELFTEST_TIMEOUT = 1800`), not a lighter check: the test's purpose is that the variant's own tests pass, which a lighter check would no longer prove. 1800 s is ~13× the unloaded time and ~3.8× the 12-at-once time; a hung selftest still fails, after 30 minutes. Every other verb keeps 300 s.

The WF-170 tracebacks are copied to `evidence/WF-172/wf170-g0b-run3-timeout.log` and `wf170-g2-full-run1-timeout.log`.

### ACs (tdd-reviewer plan: READY; AC-01 tightened per its note; approved, pause 7b6f368b814c, answer A)
- AC-01 (regression): `h(repo, "selftest")` makes exactly one `subprocess.run` call, whose argv ends with `['.harness/bin/h', 'selftest']` and whose `timeout == SELFTEST_TIMEOUT == 1800`. Seam `tests/bench_harness_support.py::h`. Proof: pin+mutant: `SELFTEST_TIMEOUT = 1800` → `300`.
- AC-02 (edge): `h(repo, "config")` and `h(repo, "cycle", "--preflight-only")` each get `timeout=300`. Seam `h`. Proof: pin+mutant: `h()` passes `SELFTEST_TIMEOUT` for every verb. Green before the fix (a guard against an over-broad fix).
- AC-03 (error): with a fake `.harness/bin/h` that sleeps 20 s and `SELFTEST_TIMEOUT` patched to 1, `h(repo, "selftest")` raises `subprocess.TimeoutExpired` within 10 s, whose `cmd` holds `.harness/bin/h` and `selftest` and whose message says "timed out after 1 seconds". Seam `h` (real subprocess). Proof: pin+mutant: the selftest branch passes `timeout=None`.

## Plan
Not structural: one constant and one branch in an existing test helper; no new module, layer, schema or ADR, so no architecture-reviewer. `[ac] red = "all"`: RED for all three ACs, then GREEN in order. Tests: one file per AC, `tests/test_bench_selftest_timeout_ac0N.py`, tagged `@ac(WF-172:AC-0N)`. `h()` must read `SELFTEST_TIMEOUT` at call time (no default argument bound at definition), so AC-03's patch takes effect.

- [x] AC-01: `SELFTEST_TIMEOUT = 1800` (module constant, with a comment citing the diagnosis) and in `h()`: `timeout=SELFTEST_TIMEOUT if args[:1] == ("selftest",) else 300`. Test: patch `bench_harness_support.subprocess.run` with a recorder returning `CompletedProcess`; one call, argv tail `['.harness/bin/h', 'selftest']`, `timeout == SELFTEST_TIMEOUT == 1800`. Mutant `AC-01-back-to-300`: `SELFTEST_TIMEOUT = 1800` → `SELFTEST_TIMEOUT = 300`.
- [x] AC-02: same recorder; `h(repo, "config")`, `h(repo, "cycle", "--preflight-only")` each `timeout == 300`. Green before the fix (guard). Mutant `AC-02-every-verb`: the conditional → `timeout=SELFTEST_TIMEOUT`.
- [x] AC-03: temp dir with `.harness/bin/h` = `import time; time.sleep(20)`; `mock.patch.object(bench_harness_support, "SELFTEST_TIMEOUT", 1)`; `assertRaises(subprocess.TimeoutExpired)`, elapsed < 10 s, `cmd` holds `.harness/bin/h` and `selftest`, `str(e)` holds "timed out after 1 seconds". Mutant `AC-03-no-timeout`: `SELFTEST_TIMEOUT if … else 300` → `None if … else 300`.

## Impact Analysis
Touched: `tests/bench_harness_support.py` (`h()`, new `SELFTEST_TIMEOUT`); three new test files. No production code, no harness code.

Riskiest points:
- A selftest that truly hangs now holds a test run for 30 minutes instead of 5 before failing (AC-03 pins that it still fails and names the call).
- An over-broad fix would give every `h()` verb 30 minutes, hiding a hung quick verb (AC-02 pins 300 s for the others).

Blast radius: test helpers only. `h()` callers: `tests/bench_human_support.py`, `tests/test_bench_core_ac04.py`, `tests/test_bench_bad_ac01.py`; only the last one's selftest call changes timeout.

Dependency manifest (re-checked against the code; no rows): no packages, tickets, contracts, infra or settings.

## Progress
- Load done: branch `fix/WF-172-bench-selftest-timeout` from `origin/main` `395d4c0`; no dependencies.
- Diagnosis done (above).
- Normalize done: tdd-reviewer plan READY; ACs, routes and scope approved (pause 7b6f368b814c, answer A, resolved `5ff846f4e281`); guard armed (4 allowed_paths, 3 ACs, all pin+mutant).
- RED: `h trace WF-172 --expect red` exit 0; AC-01 `AssertionError: None != 1800`, AC-03 `SELFTEST_TIMEOUT is not defined` (assertion), AC-02 green by design. tdd-reviewer RED: READY (one style note, applied).
- GREEN: AC-01 `fcb2314` (constant and branch in `h()`), AC-02 `a82a800`, AC-03 `4e4e7de`; one attempt each.
- G0 `h trace WF-172` exit 0; G0-scope exit 0 (4 files, no violations); G0b exit 0 (`tests`: 812 OK, 34 skipped, 2583 s; `template/.harness/tests`: 471 OK).
- G1: N/A (not configured). The three mutant diffs are saved under `mutants/`. `h mutant` refuses them (`a mutant never edits test code`: the code under test, `tests/bench_harness_support.py`, matches `[paths] test_globs = ["**/tests/**"]`), so each was run by hand the way `h mutant` does it (detached worktree of HEAD, baseline, apply, run the AC test): all three killed, `evidence/WF-172/mutants-manual-kill.log`.
- G2: tdd-reviewer final READY (deletion question: yes, six variants each fail a tagged test; one non-blocking gap, FU-2); `h verdict require WF-172 tdd-reviewer --phase g2` exit 0; `h gate full WF-172` exit 0 (selftest rc=0, full[0] rc=0: `unittest discover -s tests`, `h selftest` 471 OK, `module_view --check`). Not structural and not sensitive: no architecture or security reviewer.
- The phase was set to `g1` while G0b was still running (G0b then passed); out of order in the phase history only.
- Close: rebased onto `origin/main` `5f85d86` (WF-167/168 merged; commits now `10b1b18`, `a9b830a`, `2e10404`); re-run G0 0, G0-scope 0, G0b 0 (833 OK, 34 skipped; 471 OK), `verdict require --phase g2` 0, `h gate full` 0; `h audit` 0 (no findings, no exceptions); `h fleet scan` ok; pushed, PR #178; status `in_review`. Routing: pause `2b4f09db6e53` answered C by the lead under the human's delegation, resolved `69dd0fa38f4a`; WF-176 filed (`work/tickets/WF-176.md`, validates), follow_up signals `2e7f5bce195a`, `d947df112d78`.
- PR review: review 6489574225 at `2e10404`, six lenses, 0 findings (~40 s); dispose empty; final `2e10404`; CI selftest pass; merge pause `63f8b3090b62`.
- `h ticket sync WF-172` posted the spec as a comment on PR #172 (WF-166, unrelated: a fleet id is not a GitHub number); comment deleted (`gh api -X DELETE …/issues/comments/8010491752`, then 404). The ticket file is the source of truth.
- The close edit to this handoff once cut the sections between the Consumer Summary and Agent Outputs (a string match hit a heading named inside the summary); rebuilt from the session's earlier read of the file.

## Current state
Done: PR #178 merged as `c476ebc` (merge pause `63f8b3090b62` resolved `merged`); `h review finalize` set `done` and released the guard; memory queue applied; chore PR `chore(WF-172): harness signals` ships this handoff, the ticket files, mutants, evidence and signals.

## Do-NOT-redo
- The diagnosis measurements (above); re-running 12 at once takes ~8 minutes.
- The post-rebase gates (G0..G2, audit) at `2e10404`; they are green.

## Next steps
None for WF-172. Follow-up: WF-176.

## Resume with
`/ticket-run WF-172`

## Environment & constraints
Stdlib only. macOS, 18 CPUs; the selftest's wall time depends on the machine's load.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | G1 (`h mutant` refusal, `template/.harness/bin/commands/gates/mutant.py:99`) | `new_ticket` (pause `2b4f09db6e53`, answer C; signal `2e7f5bce195a`) | WF-176 |
| FU-2 | tdd-reviewer final (G2), non-blocking | `drop: the only callers pass the verb first, so the loosened check changes no behaviour; accepted gap` (pause `2b4f09db6e53`, answer C; signal `d947df112d78`) | — |

- FU-1 (harness): `h mutant` refuses a break in a test helper that is itself the code under test (anything under `test_globs`), so a `pin+mutant` route on a test-helper ticket cannot be proven by the tool; WF-172 proved its three by hand.
- FU-2 (tests): no test pins that `selftest` only counts as the verb (`args[:1]`); a loosened `"selftest" in args` passes all three tests.

## Agent Outputs

### 2026-12-23T21:59:35+00:00 — tdd-reviewer <!-- agent-json:2e8c6d3efc -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "non-blocking: the recorder should check that h() made exactly one subprocess.run call and that its argv contains '.harness/bin/h' and 'selftest'. Otherwise a stray second call could satisfy the assertion."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Then exactly one subprocess.run call is recorded; its argv ends with ['.harness/bin/h', 'selftest'] and its timeout == SELFTEST_TIMEOUT == 1800",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "non-blocking: this test passes before the fix (stated honestly). A whole-ticket `h trace --expect red` stays red because AC-01 and AC-03 are red (actrace.py:157 checks the combined exit code). A per-AC `/ac-red WF-172 AC-02` would not go red, so do not run RED narrowed to AC-02."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "non-blocking: patching SELFTEST_TIMEOUT to 1 only works if h() reads the module global when it is called, not through a default argument bound at definition time. Say this in the plan so GREEN does not write `def h(repo, *args, timeout=SELFTEST_TIMEOUT)`. With that version AC-03 would wait the full 20 s and fail, which is correct but costs an attempt.",
        "non-blocking: before the fix the test errors (AttributeError from patch.object), it does not fail an assertion. That is acceptable because the missing constant is the missing behaviour."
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
      "missing": "The plan cites evidence outside this ticket's folder: work/handoffs/harness/evidence/WF-170/g0b-run3-timeout.log and g2-full-run1-timeout.log. Both open and are tracked, so nothing is missing, but they are not under evidence/WF-172/. Copy them in, or name them explicitly as WF-170's shipped evidence.",
      "suggested_name": null,
      "target": "work/handoffs/harness/WF-172-bench-selftest-timeout.md:7"
    }
  ],
  "infrastructure": [
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-172/tests/bench_harness_support.py:21,157-160; patching subprocess.run (the process boundary) is acceptable as an external-boundary double, and AC-03 covers the real subprocess path",
      "requirement": "importable bench helper module h() and its module-level subprocess for patching",
      "status": "EXISTS"
    },
    {
      "notes": "tag format in .harness/config.toml:31; the per-file [ac] run at :33 matches the three planned files",
      "requirement": "one test file per AC with @ac(WF-172:AC-NN) tags",
      "status": "EXISTS"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md has no item ids, so nothing is owed; the plan's grep of h() callers and of SELFTEST_TIMEOUT is recorded",
      "requirement": "scope sweep results",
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

### 2026-12-23T22:03:46+00:00 — tdd-reviewer <!-- agent-json:d0615ac9e4 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Not a defect, style only: `__import__(\"shutil\").rmtree` works, but a plain `import shutil` at the top would read more clearly. GREEN outcome is the same either way.",
      "suggested_name": "test_a_hung_selftest_times_out",
      "target": "tests/test_bench_selftest_timeout_ac03.py:19"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_harness_support.py:157-160. The planned change (module-level SELFTEST_TIMEOUT = 1800, read inside h() when the call happens) matches all three tests.",
      "requirement": "seam tests/bench_harness_support.py::h (subprocess.run argv list, cwd=repo, timeout kwarg)",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "notes": [
    "I checked every RED helper-defect class and found none. No output is parsed by splitting on a separator, and no store, catalog or whole-table count is involved. Each test builds its own state: AC-01 and AC-02 mock the subprocess.run boundary and record calls in a local list, and AC-03 creates its own tempdir and cleans it up. There is one file per AC (ac01, ac02 and ac03, each tagged only @ac(WF-172:AC-0N)), so `[ac] run` for one AC never runs another AC's red test. The import already works, since AC-02 is green, so neither red failure comes from import, fixture or collection.",
    "AC-01 (test_bench_selftest_timeout_ac01.py:23-25): argv is the list h() builds, so the comparison argv[-2:] == ['.harness/bin/h','selftest'] is a list-to-list match, as it should be. The test asserts both the constant (1800) and the timeout kwarg (1800). The mutant where h() keeps timeout=300 fails line 25.",
    "AC-02 (test_bench_selftest_timeout_ac02.py:13-26): `record` is redefined on each pass of the loop and closes over that pass's `calls`, so the two subtests stay separate. It guards against an over-broad fix, for example applying 1800 to every verb.",
    "AC-03 (test_bench_selftest_timeout_ac03.py:16-29): the fake .harness/bin/h is started through sys.executable, so it needs no exec bit. The test patches the module constant, which only works if h() reads SELFTEST_TIMEOUT when it is called. A def-time binding such as `def h(repo, *args, timeout=SELFTEST_TIMEOUT)` would ignore the patch and run for 20 s or more, failing the <10 s assertion. That is the correct mutant, and the planned GREEN reads the constant at call time. TimeoutExpired.cmd is the argv list, so assertIn on '.harness/bin/h' and 'selftest' checks list membership and passes. str() gives \"Command '[...]' timed out after 1 seconds\" for the int 1. subprocess.run kills the child when the timeout hits, so the test finishes in about 1 s."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-23T22:50:22+00:00 — tdd-reviewer <!-- agent-json:11c2efe69d -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Not deletion-insensitive, but one weakening goes unpinned: a condition loosened to `\"selftest\" in args` (for example h(repo, \"ticket\", \"selftest\") getting 1800) passes all three tests. No AC asks for this, so it does not block.",
      "suggested_name": "test_selftest_as_a_later_argument_keeps_300_seconds",
      "target": "tests/bench_harness_support.py:164 (selftest branch condition args[:1] == (\"selftest\",))"
    }
  ],
  "infrastructure": [
    {
      "notes": "Run by hand at /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-172/work/handoffs/harness/evidence/WF-172/mutants-manual-kill.log. Each mutant has a green baseline and then a red run: AC-01 300 != 1800; AC-02 1800 != 300 (x2); AC-03 TimeoutExpired not raised.",
      "requirement": "mutant evidence for pin+mutant ACs (h mutant refuses code under **/tests/**)",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": {
    "conventions": "One test file per AC (ac01/ac02/ac03), each tagged @ac(WF-172:AC-NN) in its docstring, in tests/ with the sibling helper import that the other bench tests use. AC-03 is hermetic: its own mkdtemp repo with cleanup, and no shared state. AC-01 and AC-02 patch subprocess.run inside the module, so the only double is the process boundary. No new public entry point beyond the SELFTEST_TIMEOUT constant, and it is pinned. The coverage floor is unaffected (the change only adds tests). review-focus R-01..R-03: nothing applies, as no layer code, private/ content or guard is touched.",
    "deletion_question": "Yes. Deleting or inverting the implementation makes at least one tagged test fail in every case: (1) Remove the selftest branch so every call gets 300 (bench_harness_support.py:164). test_bench_selftest_timeout_ac01.py:25 fails (300 != 1800). AC-03 also fails, because the patched SELFTEST_TIMEOUT=1 is never read and the 20 s fake finishes without a TimeoutExpired (ac03.py:25). (2) Give every verb SELFTEST_TIMEOUT. ac02.py:26 fails for both config and cycle. (3) Drop timeout= (line 166). ac01.py:25 fails (None) and ac03.py:25 fails (nothing raised). (4) Delete the constant (line 159). ac01.py:24 getattr fails and ac03.py:17 hasattr fails. (5) Hard-code 1800 instead of reading the module global when h() is called. ac03.py:25 fails, because patching to 1 has no effect and the fake sleeps for its full 20 s. (6) Change the constant to another value. ac01.py:24/25 fails. The recorded manual kills match this reasoning."
  },
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
### What went well
- The diagnosis measured the cause before any AC: wall time grows with load (132 → 254 → 475 s), which ruled out a hang and sized the new timeout from data.
- Each AC went green on its first attempt; every gate passed on its first run.

### What went wrong
- `h mutant` refused all three breaks because the code under test lives under `test_globs`; the plan picked `pin+mutant` without checking that the tool accepts a test helper. The kills were done by hand (`evidence/WF-172/mutants-manual-kill.log`), which the evaluator cannot replay. FU-1.
- `h ticket sync WF-172` posted to unrelated PR #172; the comment was deleted. A fleet id is not a GitHub number.
- The phase was set to `g1` before G0b finished.

### What to change
- Check a `pin+mutant` route's code under test against `[paths] test_globs` at normalize (FU-1).
- Under `/fleet`, skip `h ticket sync` (memory note exists; read it before normalize 1c).

### Memory queue
Applied 2026-12-24 after the merge.
- `ticket-id-vs-pr-number.md`: a third occurrence, 2026-12-23: `h ticket sync WF-172` posted to merged PR #172 (WF-166), comment deleted; a fleet worker ran `/ticket-normalize` 1c's sync without checking the note first.
- `macos-test-suite-quirks.md` (h mutant line): `h mutant` refuses any break in a file under `test_globs`, even a test helper that is the code under test; such a ticket proves its mutants by hand in a detached worktree (WF-172).
