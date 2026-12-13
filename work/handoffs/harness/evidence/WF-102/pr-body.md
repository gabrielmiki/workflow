Closes #102

## What was built
A benchmark run now has spending limits. A trial is stopped at its cost cap, no trial starts that could pass the run's cap, and a trial that failed for a reason that is not the harness's work is retried once and then left out. A real run with small caps proved it: the first trial was stopped at its cap, the second never started, and the report says so ($0.53).

## Delivered, by AC
- **AC-01**: a trial is stopped at its cost cap ($8 by default), and the record keeps what it cost.
- **AC-02**: no trial starts past the run cap ($25 quick, $200 full); trials not started are listed, and every verdict is then inconclusive.
- **AC-03**: an infrastructure error is retried once, then its pair leaves both sides.
- **AC-04**: a successful retry replaces the failed attempt.
- **AC-05**: `--trial-cap` and `--run-cap` set the caps for one run.
- **AC-06**: a trial that runs out of time counts as not completed, instead of missing.
- **AC-07**: what is an error and what is a result is decided in one place.
- **AC-08**: a second Ctrl-C while stopping still ends Harbor and removes the trial's folder.
- **AC-09**: the caps hold in a real run.

**Decision (owner):** a capped trial counts as not passed, even when its hidden tests pass. FR-91-08's wording does not say so yet (noted on #91).

## Interfaces
- New `bench/budget.py`: `Budget`, `amount`, `TRIAL_CAP`, `RUN_CAPS`.
- `bench/ab.py`: `--trial-cap`, `--run-cap`; report sections for capped trials, errors and trials not started.
- `harness_trial.run(…, cost_cap=None)` and `HarnessAgent(cost_cap=)`; harness.json gains `capped` and `error` in model mode.
- Records gain a top-level `capped`. `usage.py` gains `provider_error` and `spent_at_least`.
- Limits: cycle 3240 s, work 3300 s, Harbor's agent limit 3600 s, one Harbor run 5400 s, a smoke trial 1200 s.

## Evidence
| AC | Test |
|---|---|
| AC-01 | `tests/test_bench_budget_ac01.py` |
| AC-02 | `tests/test_bench_budget_ac02.py` |
| AC-03 | `tests/test_bench_budget_ac03.py` |
| AC-04 | `tests/test_bench_budget_ac04.py` |
| AC-05 | `tests/test_bench_budget_ac05.py` |
| AC-06 | `tests/test_bench_budget_ac06.py` |
| AC-07 | `tests/test_bench_budget_ac07.py` |
| AC-08 | `tests/test_bench_budget_ac08.py` |
| AC-09 | `tests/test_bench_budget_ac09.py` |

- G0: exit 0 with real Docker and the real run's folder, no test skipped. **CI sets none of those flags**, so there the real checks are skipped.
- G0-scope: exit 0. G0b: exit 0, 409 tests, 17 skipped (the opt-in real checks); selftest 471 OK.
- G1: N/A (not configured).
- G2: `h gate full` exit 0. tdd-reviewer READY, architecture-reviewer APPROVE, security-reviewer PASS. No security scanner is configured, so none ran.
- The architecture and security reviews read 18f63a5. The three commits after it were read by the tdd-reviewer only: they close that reviewer's test gaps, and fix a cost cap that an unpriced model, or a failing read, switched off.
- 13 deliberate breaks of the code, each caught by a test.
- **The real run was made at 6998492, before those last fixes.** It was not repeated: for a session with only priced models the cost read is the same sum.
- The real runs found a bug the free tests had missed: the stop also ended Harbor's container. Fixed in 6998492, with a free test through real Harbor. All the runs together cost about $1.60.

## Merge danger
Two-way door: revert the commits. The blast radius is the benchmark only; `template/`, `install.py` and CI are untouched. Two defaults change: a run that would pass $25 (quick) or $200 (full) now stops early, and a failed trial is retried, which can cost up to one more trial cap.

## Scope amendments
None.

## Known limits and follow-ups
- The cost is read every 15 s, so a trial can pass its cap by one interval's spend. The simulated human's own answers are not in the cost.
- A model with no price is not counted towards the cap.
- #132: a hands-off agent can stop right after loading the ticket.
- #129: a container left after a second Ctrl-C; leftover processes after a normal end.
- #92: a full run's worst case is 30 h against the 12 h target.
- #106: a version that breaks its own preflight shows only as an error.

## Signals
Pauses, reviewer verdicts and follow-ups ship with the chore PR after the merge.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_016ryALrpTF9vuK9GPcDkkLZ
