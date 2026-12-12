Closes #126

## What was built
Model mode of the benchmark runs for real. The task image carries Claude Code, pinned; a trial reads its session transcripts in the container and hands cost and tokens to Harbor, however it ends; and the practice project has what a whole ticket needs. The first real quick run completed the ticket on both sides and passed the hidden tests: $1.92 and $1.96, 7.7 and 8.4 minutes.

Both sides of that run install the same harness (`harness_tree` `3d2d88f…`), so it shows that the benchmark works, not a difference between versions.

## Delivered, by AC
- **AC-01**: the image carries Claude Code 2.1.346, with the updater and non-essential traffic off.
- **AC-02**: usage is read from the transcripts, each message once, priced per model.
- **AC-03**: harness.json and Harbor's context get the usage after a normal end, a failure or a cancellation.
- **AC-04**: the credential is in no build, usage exec, harness.json or command line.
- **AC-05**: a real resume continues the cycle's session.
- **AC-06**: the real persona leaves no session and no trace of the hidden intent.
- **AC-07**: every record of the real quick run has cost and tokens, and at least one trial completed (both did). The trial's setup allows the loop's commands, has an origin and a git identity, and G0b finds the tests.

## Interfaces
- New `bench/usage.py`: `summarize`, `usage_command`, `read_output`, `PRICES`, `PRICES_AS_OF`.
- `harness_trial.run(…, context=None)`; harness.json gains `usage`; new `IDENTITY`, `ORIGIN`, `ADD_ORIGIN`.
- `plain-feature`: its tests move to `tests/`; the agent limit is 3600 s; `smoke.TRIAL_TIMEOUT` is 4800 s.
- **Allowed commands (R-03):** `plain-feature/harness.toml` gains `[permissions] allow`: the template's default list plus `git remote`, `git rev-parse`, `git rebase`, `git push` and `python3 -m unittest`. It applies only inside the trial's container; the deny list and the hooks are unchanged.

## Evidence
| AC | Test |
|---|---|
| AC-01 | `tests/test_bench_real_ac01.py` |
| AC-02 | `tests/test_bench_real_ac02.py` |
| AC-03 | `tests/test_bench_real_ac03.py` |
| AC-04 | `tests/test_bench_real_ac04.py` |
| AC-05 | `tests/test_bench_real_ac05.py` |
| AC-06 | `tests/test_bench_real_ac06.py` |
| AC-07 | `tests/test_bench_real_ac07.py` |

- G0: exit 0 with every real Docker and model flag on, no test skipped. **CI sets none of those flags**, so there the real checks are skipped.
- G0-scope: exit 0. G0b: exit 0, 333 tests, 3 skipped, real Docker on; selftest 471 OK.
- G1: N/A (not configured).
- G2: `h gate full` exit 0. tdd-reviewer READY, architecture-reviewer APPROVE, security-reviewer PASS. No security scanner is configured, so none ran.
- Cost check: on a real call with a subagent, `bench.usage` and Claude Code's own `total_cost_usd` both gave $0.0647294.
- 14 deliberate breaks of the usage code, each caught by a test.
- The quick run was taken at a03e60b. The next commit, 331f7bd, changes the host's limits on the usage reply, tests and a docstring; the paid run was not repeated.
- The credential's value was searched for in the results, logs, evidence and changed folders: 0 files.

## Merge danger
Two-way door: revert the commits. The blast radius is the benchmark only; `template/`, `install.py` and CI are untouched. The task's hash changes, so earlier plain-feature records cannot be compared with new ones. A model run spends money and has no cost cap until #102.

## Scope amendments
- `trial-limits`: `task.toml`, `bench/smoke.py`. A real cycle does not fit 600 s (owner's answer A).
- `trial-setup`: `harness.toml`, `instruction.md`, `human.toml`, `environment/repo/**`. The first real run stopped on the task's setup (owner's answer A).

## Known limits and follow-ups
- #129: the bootstrap script is fetched unpinned and the binary's checksum is not checked; built images are not deleted.
- #102: timeouts, caps and a timed-out trial's record.
- #103: the report's "better" and "worse" at one trial a side.
- #91: the container's network is open.

## Signals
5 `human_pause`, 12 `agent_verdict`, 6 `scope_amendment`, 5 `scope_block`, 6 `follow_up`. They ship with the chore PR after the merge.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_016ryALrpTF9vuK9GPcDkkLZ
