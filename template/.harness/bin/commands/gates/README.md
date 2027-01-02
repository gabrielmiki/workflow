# commands/gates/ — Gates (Commands layer)

**Holds:** The checks a change passes before it is committed (G0, G0-scope, G0b, G2), the mutant check, and the one commit path that runs them.

**A module belongs here when:** It runs or records a gate. Checked: it imports only other gates.

The rules are in ADR-0005 and ADR-0006; the module view is `docs/architecture.md`.

| Module | Status | Why |
|---|---|---|
| `actrace.py` | ADAPT | G0 (`h trace`; named to avoid shadowing the stdlib `trace`). A language-neutral `@ac(ID:AC-NN)` tag replaces a framework marker. "No tests collected" counts as red (the run is `acrun.py`'s). `--expect red` for /ac-red, `--ac AC-NN` for one criterion. A verify-only area runs its `verify` commands instead |
| `scopecheck.py` | NEW | G0-scope: the branch diff must stay within allowed paths plus amendments, with no evidence file on it (they ship in the chore PR). Violations: `denied`, `evidence`, `out_of_scope` |
| `gate.py` | NEW | `h gate g0b · full · security`. `entries` reads every configured command list (`"cmd"` or `{run, when, cold, cause}`): `[gates]`, `[runtime] up`/`prepare`, `[areas.<name>] verify`; `h commit` and G0 use it too. G0b selects the touched areas' `test_dirs` plus `area_always` for `{area_dirs}` (a glob entry keeps the matches whose parent holds a changed file, a plain folder is the area's own and always runs) and records `selected` and `dirs`; G2 runs `gates.full`; `security` prints the scanner output for security-reviewer; `prepare` runs `[runtime] up` and `prepare` before G1. Each records its gate in the state; G0b, G2 and `prepare` emit `gate_failure` per red command, filed under the entry's `cause` (by default `test` for G0b, G2 and the selftest, `runtime` for `prepare`). `run_checks` is the one loop that runs a gate's commands: the running marker, the report, the red list and the `gate_failure` record; `h commit` runs its checks through it too |
| `commit.py` | KEEP (generalised) | The only commit path while armed. With `--ac` it owns the AC attempt counter: `[gates] fix` first, then the AC's tests (red = one attempt, exit 3 at the cap), then the light and typecheck checks (red = a `commit_refusals` count with its cause, never an attempt). Commits only the listed files. Its checks run through `gate.run_checks` |
| `mutant.py` | NEW | `h mutant <ID> --ac AC-NN --diff D --test T`: the proof for a `pin+mutant` AC. Applies a saved break (under the handoff's `mutants/`, never in test, harness or evidence files) in a throwaway worktree of `HEAD` and runs the test before and after; only `killed` counts; a break that leaves no test to run is `broken`. Recorded as gate `mutant:<AC>`. Runner from `acrun.py` (`[mutant] run` or `[ac] run`) |
| `quiet.py` | NEW | `h quiet --name <label> -- <cmd…>`: any noisy command through `runs.report`, exit code unchanged (safe where `\| tail` is not); a run of 10 minutes or more leaves `gate_run` through `gate.record_slow_run` |
