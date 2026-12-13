# WF-102: Benchmark: budget caps and infrastructure errors

## Consumer Summary
- **A run has two caps.** `python3 bench/ab.py <base> <candidate> --level quick|full [--trial-cap USD] [--run-cap USD]`:
  8 a trial; 25 (quick) or 200 (full) a run. A trial starts only if the spend so far plus the trial cap fits the run cap
  (`bench/budget.py`). Trials not started are listed, and every verdict is then inconclusive.
- **A capped trial is a result:** `pass` false, `completed` false, its cost kept, also when its hidden tests pass
  (owner's option A; FR-91-08 says otherwise, noted on #91). Records gain a top-level `capped`: `"cost"`, `"time"` or null.
- **An error is not a result:** `record.failure(...)` gives one of fixed sentences. The trial is retried once, in
  `<folder>-retry`; after a second error its pair leaves both sides. Its spend counts in the run cap.
- **`harness_trial.run(..., cost_cap=)`** and `HarnessAgent(cost_cap=)`: the model part runs under `_Watch`, which reads the
  cost every 15 s. Harness.json gains `capped` and `error` in model mode only.
- **Limits:** cycle 3240 s, work 3300 s from the start of `run`, Harbor's agent limit 3600 s, one Harbor run 5400 s,
  a smoke trial 1200 s.
- **Gotchas:** a trial can pass its cap by one 15 s interval. The persona's spend is not in the cost. A model missing from
  `usage.PRICES` is not counted: the cap then acts on the priced part only (`usage.spent_at_least`). The stop spares the
  container's own processes, listed before the agent starts: a container lives as long as its first `sleep`.
- **Real checks:** `BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1`, and `BENCH_CAP_RUN=<absolute results folder>` for AC-09.

## Context
Issue #102. PRD `work/prd/91-benchmark-v0.md`: FR-91-15, FR-91-16 (and FR-91-17: the caps apply to the
reported cost in both auth modes). Depends on WF-101 (merged, 87f9bd5) and builds on WF-126 (c113d07).
Three comments on the issue add to it: WF-98 FU-3 (which cycle exits are errors), WF-101 FU-2 (a second
Ctrl-C), WF-126 FU-1 (the time limits).

What the code does today:
- Nothing stops a trial on cost, and nothing limits a run's cost (`bench/ab.py` `_trials`).
- The cycle's own limit and each resume's are 5400 s, longer than Harbor's 3600 s for the agent
  (`bench/harness_trial.py` `RESUME_TIMEOUT`, `cycle.py` `CYCLE_TIMEOUT`). Harbor always fires first, and the
  trial's `human` is then never written, so `completed` is missing and the trial leaves the statistics.
- A failed trial is never retried. One with a `result.json` is recorded with missing measures.

Measured first:
- `evidence/WF-102/stop-prototype.txt`: `kill(-1, SIGKILL)` from a second exec ends everything the trial
  started, also a process that ignores SIGTERM or has its own session, and leaves the container up.
- `evidence/WF-102/provider-error.txt`: after a provider failure the session's last assistant record has
  `isApiErrorMessage: true`, with an `error` kind and an HTTP status when there was a reply.
- `evidence/WF-102/harbor-errors.txt`: Harbor's timeout classes, and where an exception is recorded.

## Terms
- **Capped:** a trial the benchmark stopped, `by` `cost` or `time`. It is a result: it stays in the
  statistics with `pass` false, `completed` false and the cost it reached. A trial that ended by itself is not
  capped, whatever its final cost.
- **Error:** a trial that failed for a reason that is not the harness's work. It is retried once, then its
  (task, repeat) pair leaves the statistics.
- **Spent:** the sum, over every attempt, failed ones included, of: the reported cost when there is one; 0 when
  a readable result.json shows the agent never started (no `agent_execution`); otherwise the trial cap. So an
  attempt with no readable result.json, or whose folder was removed after Harbor's timeout, counts the trial cap.
- The trial's cost is as WF-126 defined it: the harness's own spend, without the persona's few answers.
- **The report's sections**, in this order, each only when it has a line: the comparison (only when a pair is
  complete), `## Capped trials`, `## Errors`, `## Not started: the run cap`. They replace `## Trials without a
  result`. Each is a list in schedule order, and a trial is in at most one of them. `## Errors` and `## Not
  started` open with: `The other version's trial of the same task and repeat is left out too.` In `## Not started` the
  `Spent …` line (AC-02) comes before it.

## Acceptance criteria (approved 2026-12-12, pause e7a09819b8bf, option A; revision 3)
Proof routes: none. `[runtime]` is not configured, so G1 is N/A (as WF-96..WF-126).

### AC-01: A trial is stopped at its cost cap
Given a model-mode trial with a cost cap of $8 whose transcripts' cost is read every `COST_POLL` (15) seconds
while the cycle, the persona or a resume runs
When a read gives <cost>
Then <outcome>
**The stop:** the stop command runs in the container; no persona, resume or other agent exec follows; `run` returns
without raising; the store copy and the closing usage read still run; harness.json has `capped: {"by": "cost",
"limit": 8.0}` and `human` whole, with `completed` false and `reason` `stopped at its cap`. The stop and the cost
reads get no environment, so no credential.
Examples:
| cost | outcome |
|---|---|
| 7.99 | nothing is stopped; `capped` null |
| 8.00, during the cycle | the stop, with `human` = `{completed: false, reason: "stopped at its cap", rounds: 0, scripted: 0, persona: 0, answers: []}` |
| 8.00, during a persona call | the stop; the answers already given and their counts are kept; no resume |
| 8.00, during a resume | the stop; the answers already given and their counts are kept |
| 8.00, and the stopped exec does not return | the stop; after `STOP_WAIT` (30 s) the exec is cancelled |
| 8.00 first seen by the closing read | not stopped, `capped` null, the real cost recorded |
| unreadable or missing | nothing is stopped; the next read is tried (the time limit still holds) |
| no cost cap (`cost_cap=None`, today's callers) | no cost read while it runs |
| no-model mode | harness.json has exactly today's keys: no `capped`, no `error` |
| `HarnessAgent(cost_cap=8.0)`, `"8.0"`, absent | `run` gets `cost_cap` 8.0, 8.0, None |
| the real stop command in the real image (Docker, no model), over a process in its own session and one ignoring SIGTERM | both end, and the container is still up |
| `record.build` of a capped trial whose verifier gave reward 1 | `pass` false, `completed` false, its `cost_usd`, `tests_passed` as the verifier counted, top-level `capped: "cost"` |
| `ab.main`, one trial capped | stdout `… : capped`; its pair is in the records; the report has `## Capped trials` with `- <task> r<k> <a\|b>: cost` |
Seams: `bench.harness_trial.run(…, cost_cap=)` with a recording env; `HarnessAgent`; `docker run` of the image (opt-in,
as WF-98's Docker tests); `bench.record.build`; `bench.ab.main`.

### AC-02: No trial starts past the run cap
Given a run whose trials report scripted costs, with a trial cap T and a run cap R
When the next trial is due
Then it starts only if `spent + T <= R`; otherwise neither it nor any later one starts, the run ends with exit 0, the
report lists each unstarted trial under `## Not started: the run cap` (`- <task> r<k> <a|b>`) after the line `Spent
$<x.xx> of $<R>; a trial may cost $<T>.`, and every measure's verdict in the comparison is `inconclusive`
Examples:
| T, R | costs, in order | started |
|---|---|---|
| 8, 25 | 7, 7, 6 (spent 20) | 3 of 4 |
| 8, 25 | 5, 6, 6 (spent 17: 17 + 8 = 25) | 4 of 4, and the verdicts are as computed |
| 8, 25 | missing, missing, 1 (8 + 8 + 1 = 17) | 4 of 4 |
| 8, 25 | missing, missing, 2 (18) | 3 of 4 |
| 8, 10 | 7 | 1 of 4: no pair is complete, so the report has the header and the section, no table |

The comparison still shows the differences and intervals; only the verdicts change. A pair with an unstarted trial
is in neither records file.
Seams: `bench.ab.main(argv)` with the fake Harbor; `bench.compare.compare(…, unfinished=True)`.

### AC-03: An infrastructure error is retried once, then excluded
Given a trial that fails with an error (<attempts>)
When the run handles it
Then <outcome>
Examples:
| attempts | outcome |
|---|---|
| its environment fails to build twice (cost 0) | Harbor ran it exactly twice, one right after the other, the second in `jobs/<NN>-<a\|b>-<task>-r<k>-retry/`; one stdout line, ending `: error`; its pair is in neither records file; `## Errors` has `- <task> r<k> <a\|b>: the trial could not run; retried: the trial could not run`; the later trials run; the verdicts are as computed (an error alone leaves nothing unfinished); exit 0 |
| two different errors | the line gives both: `<first reason>; retried: <second reason>` |
| T 8, R 25, costs 7, 7, then an error that cost 6 (spent 20) | the retry does not start: `<reason>; not retried: the run cap`; the trial is under `## Errors` only, the later ones under `## Not started: the run cap`; the verdicts are inconclusive; exit 0 |
Seam: `bench.ab.main(argv)` with the fake Harbor answering per attempt.

### AC-04: A successful retry replaces the failed attempt
Given a trial that fails with an error once, with a reported cost of $1, and then succeeds
When the run handles it
Then its record is the second attempt's, the first is in no record and no statistic, and the report has no `## Errors`;
and the $1 counts as spent: with T 8, R 25 and costs 1 (error), 7, 5, 5 (spent 18) the 4th trial does not start
Seam: `bench.ab.main(argv)`.

### AC-05: Caps can be set per run
Given <options>
When `ab.main` runs
Then <outcome>
Examples:
| options | outcome |
|---|---|
| `--level quick`, costs 7, 7, 6 | every model trial gets `--ak cost_cap=8.0`; the report says `Spent $20.00 of $25.00; a trial may cost $8.00.` |
| `--level full`, 24 trials at 8.0 and then one at 0.5 (192.5) | `cost_cap=8.0`; 25 trials start, and the line says `of $200.00` |
| `--trial-cap 4 --run-cap 10`, costs 3, 3, 1 | `--ak cost_cap=4.0`; 3 of 4 trials start, and the line says `of $10.00; a trial may cost $4.00` |
| a cap of 0, negative, `nan`, `inf` or text | exit 2, the option named |
| a trial cap over the run cap | exit 2, naming both |
| quick or full with a `--model` that has no price in `bench.usage.PRICES` | exit 2, naming the model: its cost could not be capped |
| `--level smoke` with an unpriced `--model` | not refused: smoke runs no model |

Every refusal comes before the preflight: no harbor, docker or git process, and no run folder.
Seam: `bench.ab.main(argv)`.

### AC-06: A trial that runs out of time counts as not completed
Given the trial's own time limit `WORK_LIMIT` (3300 s from the start of `run`)
When <what>
Then <outcome>
Examples:
| what | outcome |
|---|---|
| the limit passes during the cycle, a persona call or a resume | AC-01's stop, with `capped: {"by": "time", "limit": 3300}` |
| `h cycle` ends with 124 (its own timeout) | `capped: {"by": "time", "limit": 3240}`, `human` as for a stop during the cycle, no persona and no resume |
| Harbor cancels the trial all the same | harness.json has `capped: {"by": "time", "limit": null}`, `human` as for a stop during the cycle, and the usage; the cancellation goes on to Harbor. Its record has `pass` false and `completed` false |
| the limits of every task are compared | the cycle gets `CYCLE_TIMEOUT` = 3240 < `WORK_LIMIT`; `WORK_LIMIT` + `STOP_WAIT` + the store copy (60) + the usage read (120) = 3510 < the agent limit (3600); build + agent + closing + verifier < `smoke.TRIAL_TIMEOUT` (raised to 5400) |
| a smoke trial hangs | `smoke.check`, with `SMOKE_TIMEOUT` (1200 s: build 600 + verifier 300 + room) lowered to 1, returns `<task>: oracle: harbor timed out after 1 s`; a model trial keeps `TRIAL_TIMEOUT`, which stays `run_trial`'s default, read at call time |
Seams: `bench.harness_trial.run` with a recording env; `bench.record.build`; `smoke.check`; the constants.

### AC-07: What is an error and what is a result
Given a finished trial where <what happened>
When `bench.record.failure(trial_dir)` classifies it, **the first matching row winning**
Then it returns <reason>, one of a fixed set of sentences
Examples:
| | what happened | reason |
|---|---|---|
| 1 | no trial folder, or no readable result.json (Harbor's own timeout included) | `no result from Harbor` |
| 2 | `AgentTimeoutError` or `VerifierTimeoutError` | none: a result |
| 3 | any other exception (a build or a setup step that fails), also when the ticket was completed | `the trial could not run` |
| 4 | capped or completed | none: a result |
| 5 | the cycle ended 1 and its output has no `PREFLIGHT OK` | `the preflight failed` |
| 6 | the cycle ended 2 and no usage was read (the CLI is missing, a usage error) | `the cycle did not start` |
| 7 | the session's last assistant record is an API error with status 401, 402, 403, 408, 429 or 5xx, or with no status and the kind `server_error` | `the provider failed` |
| 8 | anything else: any other API error (400, 404, 413, another kind), one followed by a normal answer, any other exit | none: a result |

Rows 4 to 8 are decided in the trial and written as harness.json's `error` (a sentence or null).
| harness.json | `failure` |
|---|---|
| missing, unreadable, or without `error` | none |
| `error` a string outside the set, or not a string | `the trial could not run`; the string is in neither the report, stdout nor the records |
| `capped` anything but an object whose `by` is `cost` or `time` | not capped; its text is in neither the report, stdout nor the records |

"The session's last assistant record": among the records of all the texts with `isSidechain` false, the one with the
latest `timestamp`. The transcripts are the agent's to write, so a false "error" is possible: it removes the pair from
both sides and is listed, so it gains nothing unseen.
Seams: `bench.usage.provider_error(texts)`; `bench.harness_trial.run`; `bench.record.failure`; `bench.ab.main` for the
hostile string.

### AC-08: An interrupted stop still ends Harbor
Given a Harbor that ignores SIGTERM, being stopped after a first Ctrl-C
When a second Ctrl-C arrives during the grace wait (the fake records the SIGTERM it got in a file outside the run
folder; the second interrupt is sent only after that file appears, with a `TERM_GRACE` longer than the test)
Then Harbor's process group gets SIGKILL, the trial's job folders are removed, no file of the run folder holds a
credential after the escaped writer's delay, and `KeyboardInterrupt` is raised
Seam: `bench.ab.main(argv)` with the lingering fake (WF-101 FU-2).

### AC-09: The caps hold in a real run
Given Docker, Harbor and the subscription credential
When `python3 bench/ab.py v1.0 HEAD --level quick --trial-cap 0.50 --run-cap 0.90` runs
Then the first trial's harness.json is capped by cost with a cost from $0.50 to $1.00, under 15 minutes after it
started; the second trial has no job folder; `report.md` has `## Capped trials` with the first, `## Not started: the
run cap` with the second, and no comparison; and `exit.txt` holds 0
Seam: the results folder, named by `BENCH_CAP_RUN`, where the operator's command writes its exit code to `exit.txt`
(as WF-126 AC-07). Opt-in: it skips without the variable, and `BENCH_REQUIRE_MODEL=1` turns that skip into a failure.
**It spends about $0.55, at most $1.**

## allowed_paths (approved)
- `bench/budget.py` — new: the caps, the spend and "does the next trial fit" (the PRD's budget scheduler seam)
- `bench/ab.py` — the two options, the run cap, the retry, the report's sections
- `bench/harness_trial.py` — the watch, the stop, the time limit, `capped` and `error`
- `bench/harbor_agents/harness.py` — passes `cost_cap`
- `bench/record.py` — a capped trial's measures; `failure`
- `bench/compare.py` — `unfinished`
- `bench/usage.py` — `provider_error`
- `bench/smoke.py` — the limits and the interrupted stop
- `tests/test_bench_budget_ac*.py`, `tests/bench_budget_support.py` — new tests
- `tests/fake_harbor.py`, `tests/bench_ab_support.py` — a cost per trial, an outcome per attempt
- `tests/test_bench_ab_ac12.py` — pins "a trial with an exception is recorded"; it is now an error (the contract changes)
- `tests/test_bench_ab_ac05.py` — pins the cycle's exact environment (`CYCLE_TIMEOUT` joins it) and a lingering trial, now retried
- `tools/module_view.py`, `docs/architecture-implementation.md` — name the new module

## Scope sweep
- `TRIAL_TIMEOUT` is patched in `test_bench_smoke_ac04` (run_trial's default) and `test_bench_ab_ac05` (twice): it
  stays `run_trial`'s default, read at call time, so smoke_ac04 needs no edit. `test_bench_human_ac10`
  (RESUME_TIMEOUT <= 5400) and `test_bench_real_ac07` (agent >= 3600, TRIAL_TIMEOUT > the phases) stay true.
- `test_bench_harness_ac05` pins the exact no-model harness.json (Docker): stays true, no new key in that mode.
- `no_result` / `exception` in tests: ab_ac05 and ab_ac12 (allowed_paths); smoke_ac04 is smoke only, never retried.
- ab_ac12: its exception, no-result and section tests move to the new contract (an error is retried and listed; an
  attempt with no result counts the trial cap, so those runs set a higher `--run-cap`).
- ab_ac05's lingering trial is now retried: its final wait moves past the second attempt's escaped writer.
- The fake Harbor writes no cost, no `agent_execution` and one exception type, and answers the same each time. It gets a
  default cost, all of those, an outcome per attempt and a SIGTERM marker. `UsageEnv` is extended by a subclass in
  the new support module.
- `PRICES`: the WF-101 tests use claude-sonnet-5-5 and claude-opus-5-5, both priced.
- `.harness/checklists/scope-sweep.md` has no items.

## Dependency manifest
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| WF-101 | Internal code | #102 | on origin/main | proceed |
| WF-126 | Internal code | #102 comment | on origin/main | proceed |
| The subscription token, Docker, Harbor 0.28.0 | Config / infra | AC-09 | used by WF-126 | proceed |

## Impact Analysis
**Modules.** `bench/` only, outside the installed template; no harness code changes (NFR-91-04). Dependencies keep one
direction: `ab` → `budget`, `record`, `compare`, `usage`, `smoke`, `harness_trial`; `harness_trial` → `record` (new),
`usage`, `scrub`, `simulated_human`; `record` → `scrub`, `simulated_human`; `budget` and `usage` import nothing of bench.

**Riskiest points.**
1. The stop: a process that survives it goes on spending. The stop command repeats `kill(-1)` three times, a second
   apart, so an exec that was just starting is caught (and nothing of ours may run before it is over, rule 5); AC-01's Docker row and AC-09 prove it for real.
2. Concurrency: the watch runs beside the cycle and the simulated human, and Harbor may cancel all of it. The closing
   reads must run once, after the watch is over, however the model part ends (WF-126 AC-03 stays green).
3. Classification: a harness failure taken for an error would leave the statistics. Only the fixed rows of AC-07 are
   errors, and every one is listed.
4. The credential: the stop and the cost reads get no environment. harness.json's new values are fixed words and numbers.

**Blast radius.** Two-way door: revert the commits. Nothing stored changes shape except the trial records, which gain a
top-level `capped` that compare ignores. WF-103 and WF-110 read the records and the report's new sections.

## Plan
Common: `tests/bench_budget_support.py` (a `UsageEnv` subclass with one usage answer per read, and cycle, persona and
resume execs that end on the stop command or hang); the fake Harbor gets `cost` (default 0.5), `agent_execution`,
`exception_type`, `attempts` (a list of outcomes) and a SIGTERM marker; `expected_report` gets the three sections.

### AC-01
- [x] `harness_trial`: `COST_POLL` 15, `STOP_WAIT` 30, `STOP_COMMAND` (`exec python3 -I -c …kill(-1)…`), `run(…, cost_cap=None)`.
- [x] `_Watch`, with these rules (architecture review, round 1):
  1. **One way in.** The cycle and the whole of `drive` run through `_Watch.exec`: `drive` is handed the watch as its
     `env`, so its status, store and resolve execs are covered as the persona and the resumes are.
     `simulated_human.py` is not changed.
  2. **A stop is an ordinary failed result.** Once capped, `_Watch.exec` starts nothing and returns exit 137 with no
     output. An exec in flight is waited for until `STOP_WAIT` after the cap, then cancelled, and gives the same
     result. So `drive` ends by itself and returns its counts, and no answer is recorded after the stop
     (`h signal resolve` is refused too). The watch's own cancellation never leaves as
     `CancelledError`.
  3. **The time limit does not wait for a read.** A cost read gets at most the time left to `WORK_LIMIT` (and
     `USAGE_TIMEOUT`); past it the read is dropped and the time stop runs. The transcripts are parsed off the event loop.
  4. **The first cap wins.** Exit 124 or a cancellation never overwrites one that is set.
  5. **Ending the watch.** Not capped: it is cancelled and awaited (a read in flight is dropped). Capped: the stop is
     never cancelled; it is awaited, bounded by its own timeout inside `STOP_WAIT`, before the first closing exec.
  6. **Harbor's cancellation** cancels and awaits the exec in flight and the watch, sets `capped` by time with limit
     null when none is set, runs the same bounded stop (the agent would go on in the container otherwise), does the
     closing reads, then goes on to Harbor. No task is left.
- [x] **`run` owns the final `human`.** After the watch is over and `capped` is set, it is `drive`'s counts and answers
  (zeros when `drive` never ran) with `completed` false and the fixed reason, whatever `drive` returned. One exception:
  the value `drive` returned has `completed` true (its own status read, nothing read after the stop), so the trial ended
  by itself and `capped` is null although a stop may have run. After Harbor's cancellation `drive` returned nothing, so
  the exception never applies there.
- [x] The closing reads: the store copy, then the transcripts, once each. The texts of that one read feed both
  `usage.summarize` and `usage.provider_error`.
- [x] `record` owns the vocabulary of harness.json's two new keys: the error sentences, the words `cost` and `time`, the
  stop's reason and the check of a `capped` value. `harness_trial` imports those names only; `ab` asks `record`.
- [x] Tests beside the approved rows: a cost read that hangs across `WORK_LIMIT`; no closing exec before the stop exec
  has returned; a cap during a status, a store and a resolve exec; Harbor's cancellation before a cap and during the
  stop, with no task left.
- Accepted: the stop's own failure is not recorded. Only an agent that replaced the container's python3 could cause it;
  the trial still ends within `STOP_WAIT`, and Harbor then removes the container.
- [x] `HarnessAgent(cost_cap=)` → a float or None.
- [x] `record.build`: a top-level `capped`, and `pass` and `completed` false when it is set.
- [x] `ab`: `--ak cost_cap=`, the `: capped` line and `## Capped trials`.
### AC-02
- [x] `bench/budget.py`: `TRIAL_CAP`, `RUN_CAPS`, `Budget(trial_cap, run_cap)` with `spent`, `fits()` and `add(cost)`
  (`None` counts the trial cap). `record.cost(trial_dir)`: the cost, 0 when the agent never started, or None.
- [x] `ab`: one function handles one scheduled trial (attempt, classify, retry) and returns an `Outcome`. The loop only
  schedules, and the pairs, the sections and `unfinished` are all derived from the list of outcomes.
- [x] `fits()` is asked before every attempt; `compare.compare(…, unfinished=False)` sets the verdicts.
- [x] `tools/module_view.py` and its generated view name `budget.py`.
### AC-03, AC-04
- [x] `ab`: an attempt that `record.failure` names is retried once in `<folder>-retry`. The later attempt is the
  trial when it is a result. Otherwise the pair is dropped and the line keeps both reasons.
- [x] `tests/test_bench_ab_ac12.py` and the lingering test of `test_bench_ab_ac05.py` move to the new contract.
### AC-05
- [x] `--trial-cap`, `--run-cap` (argparse type: finite, over 0); the two refusals before `preflight`.
### AC-06
- [x] `WORK_LIMIT` 3300, `CYCLE_TIMEOUT` 3240 in the cycle's environment; 124 and a cancellation set `capped`.
- [x] `smoke.TRIAL_TIMEOUT` 5400, `smoke.SMOKE_TIMEOUT` 1200, `run_trial(…, timeout=None)`.
### AC-07
- [x] `record`: the fixed sentences and `failure(trial_dir)`; `usage.provider_error(texts)`; the trial writes `error`.
### AC-08
- [x] `smoke._stop`: SIGKILL in a `finally`; `run_trial`: `_remove_new` in a `finally`.
### AC-09
- [x] `test_bench_budget_ac09.py` reads `BENCH_CAP_RUN`; the run itself is made once, after G0b and before G2.

## Plan revisions
- **The stop spares the container's own processes** (2026-12-13). The plan's `kill(-1)` ended Harbor's container: its PID 1
  is a shell that lives only as long as its own `sleep`. Found by the second real cap run
  (`evidence/WF-102/cap-run/container-gone/`). `PROCESSES_COMMAND` lists them (PID and start time) before the agent's first
  exec, and `STOP_COMMAND` is followed by that list. AC-01 gains three tests; one runs the real Harbor with a stand-in for
  `claude`, free, and fails on the old stop.
- **`RESUME_TIMEOUT` is `WORK_LIMIT`** (was 5400), a backstop: the watch stops the trial first.
- Exit 124 starts the stop too (something the cycle left could go on), so rule 5 holds as written for every cap.
- **A model without a price no longer switches the cost cap off** (2026-12-13, from the G2 architecture and security reviews).
  AC-01's row "unreadable or missing: nothing is stopped" is narrower now: when the total is missing because one model has no
  price, the trial is stopped once the models that have one reach the cap (`usage.spent_at_least`). The recorded cost stays
  null with its reason. A read that fails in any way counts 0 and the watch goes on. The real run of AC-09 was made at
  6998492, before this; for a session with only priced models the sum is the same.

## Real runs (AC-09), $1.63 in all at most
| when | what | cost | outcome |
|---|---|---|---|
| 2026-12-12 | the AC-09 command | $0.21 | both agents ended by themselves after loading the ticket (`cap-run/first/`) |
| 2026-12-12 | one trial outside Harbor, cap $0.30 | $0.34 | stopped, nothing left running |
| 2026-12-13 | the AC-09 command | about $0.50-0.55, unread | capped, then the container was gone (`cap-run/container-gone/`) |
| 2026-12-13 | the AC-09 command, after the fix | $0.53 | **proved** (`cap-run/green/`) |

Approved at pauses e7a09819b8bf (about $1), 04d40296999a and 0ee0a6b7ae80 (at most $1 more each).

G1: N/A (not configured).

## Points settled at the approval
1. A capped trial counts as not passed even when its hidden tests pass (the ticket's assumption). FR-91-08 alone
   would say "passed".
2. The cost is read every 15 s, so a trial can pass its cap by one interval: cents at today's rate (about $0.25 a
   minute). The run cap inherits that overshoot for its last trial.
3. The worst case of a full run (30 trials, one at a time, 60 minutes each) stays 30 h against NFR-91-05's 12 h.
   Measured trials take 8 minutes, so about 4 h. No wall-clock cap here; tuning is #92.
4. The pause-free leftover: after a SIGKILL, a container Harbor did not remove is not looked for (accepted in WF-101).

## Progress
All nine ACs done; G0, G0-scope, G0b, G2 green at 0686341 (G0 with every real flag on, nothing skipped). G1 N/A.

## Current state
Done: PR #133 merged on 2026-12-13 as 9cb74de. Cross-family review: 0 findings from six lenses, at the merged head.

## Next steps
None. Follow-ups are below; the suggested next ticket is #103.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | cap-run/first | new_ticket: in a hands-off run the agent can stop right after `/ticket-load` ("Stop after the summary" read literally); both agents did on 2026-12-12 | #132 |
| FU-2 | architecture minor | comment_on #91: FR-91-08 should say that a capped trial is not passed | #91 |
| FU-3 | security P3 (2)-(4) | comment_on #129: look for a container left after a second Ctrl-C, and say so; end leftover processes when a trial ends normally; a cost read can miss skipped files | #129 |
| FU-4 | points settled 3, real runs | comment_on #92: worst case 30 h for a full run against 12 h | #92 |
| FU-5 | architecture uncertain | comment_on #106: a version that breaks its own preflight shows only under Errors, so it never counts as worse | #106 |
| FU-6 | architecture minor | drop: split the watch out of `harness_trial.py` when it next grows | none |
| FU-7 | tdd final, round 2 | drop: the late-process test ignores its timer's exit code; the one-round mutant is caught | none |

## Post-mortem
### What went well
- The free stand-in for `claude` through real Harbor made the container bug reproducible without paying again.
- 13 deliberate breaks of the code at G2, each caught by a test.

### What went wrong
- The stop was prototyped in a container started by hand (`sleep infinity` as PID 1). Harbor starts `sh -c "sleep infinity"`,
  which dies with its sleep. The paid run found it.
- The first paid run proved nothing: both agents stopped after loading the ticket.
- Two tests interrupted the process in a way that does not wake a waiting main thread, so they were slow.
- The cost cap was off with an unpriced model; two G2 reviews found it, no AC row asked.

### Harness gaps
- `/ticket-load` ends with "Stop after the summary", which a headless agent may obey under `/ticket-run` (FU-1).
- G2's deletion question again found unproven behaviour that RED had passed (seen in WF-126 too).

### Memory queue
- benchmark-plan.md: WF-102 done (caps 8 / 25 / 200); about $1.60 of real runs; next #103.
- new: a test container standing in for Harbor's is started as Harbor does, `sh -c "sleep infinity"`.

## Agent Outputs

### 2026-12-12T20:16:34+00:00 — tdd-reviewer <!-- agent-json:1a155554b4 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The When clause covers 'the cycle, the persona or a resume', but no Examples row reaches the cap during a persona call. The outcome there is undefined: bench/simulated_human.py:207 turns any persona exception into 'persona error: ...', and nothing says which reason wins.",
        "The shape of `human` is not given when the cap fires during the cycle, before `drive` has run. If only `completed` is written, record._human reports scripted, persona and expected_missed as missing (bench/record.py:195-208).",
        "The trial may end between two polls. The final read is >= 8.00 and the run did not reach in_review (for example cycle exit 3). No row says whether that is capped. It decides `pass` and `capped` in the record.",
        "STOP_WAIT has no value, although AC-06 does arithmetic with it.",
        "Whether the stop really ends everything in the container cannot be proved with a recording env. It is shown only by the one-off evidence/WF-102/stop-prototype.txt.",
        "No seam covers the adapter: nothing asserts that HarnessAgent turns the --ak value `cost_cap` into the number `run` gets. A missing pass-through would show only in the paid AC-09 run.",
        "tests/test_bench_harness_ac05.py:29-31 asserts the exact dict of a no-model harness.json. The AC must say that no-model mode gains no `capped` or `error` key."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add these rows. (1) '8.00, during a persona call -> the same stop, earlier answers kept, no resume'. (2) '>= 8.00 first seen by the closing read, not in_review -> <capped or null, pick one>'. (3) 'HarnessAgent(cost_cap=8.0 or \"8.0\") -> run gets cost_cap 8.0; absent -> None'. (4) 'no-model mode -> harness.json keys unchanged'. State the full `human` object for a stop during the cycle: {completed: false, reason: <fixed sentence>, rounds: 0, scripted: 0, persona: 0, answers: []}. Give STOP_WAIT a number. Say that the store copy and the usage read still run after the stop, and that the stop and the cost-read execs get no credential.",
      "testable": false
    },
    {
      "ac": "AC-02",
      "issues": [
        "The Terms do not say what an attempt with no readable result.json counts. 'Never started' (0) and 'started, no cost' (T) cannot be told apart without agent_execution. This changes outcomes: in tests/test_bench_ab_ac12.py:50-57, 4 quick trials all fail without a result. Counted at 8 each, the run stops after 3 attempts (24 + 8 > 25). Counted at 0, all 8 attempts run.",
        "The fate of the existing `## Trials without a result` section (bench/ab.py:149-150) is not stated. A pair with an unstarted trial, or with an error, could be listed there as well as in the new sections. The report text is asserted exactly by expected_report (tests/bench_ab_support.py:300-309).",
        "'Every measure's verdict is inconclusive' has nothing to apply to when no pair is complete, as in AC-09. The expected report for that case is not stated."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add to the Terms: 'an attempt with no readable result.json, or whose folder was removed after Harbor's timeout, counts <T or 0>'. Counting T is the safe choice for a cap. If T is chosen, the tests in ab_ac12 must be re-planned for the run cap. State whether `## Trials without a result` is removed or kept, give the section order, and say that each pair is listed once. Add the line: 'no complete pair: no comparison table, only the sections'.",
      "testable": false
    },
    {
      "ac": "AC-03",
      "issues": [
        "`<reason>, twice` is undefined when the two attempts fail for different reasons, such as a preflight failure and then a provider failure.",
        "The refused-retry example does not say what follows. The retry is refused because spent + T > R, so by AC-02 no later trial can start either. The AC's main Then says 'the run goes on with the next trial'.",
        "It is not stated whether a pair excluded by an error, with no unstarted trial, leaves the verdicts as computed or makes them inconclusive.",
        "The cost of a failed attempt is not given in the example. Whether the retry starts depends on it."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Define the line for two reasons, for example '<second reason>, twice' or '<first reason>, then <second reason>'. For the refused retry, state that the later trials are listed under `## Not started: the run cap`, that the failed trial is listed only under `## Errors`, that verdicts are inconclusive, and that the exit is 0. Give scripted costs. State that an error alone does not set `unfinished`.",
      "testable": false
    },
    {
      "ac": "AC-04",
      "issues": [
        "'The first attempt's $1 counts as spent' has no observable in the AC as written: nothing in the report shows the spend unless the run cap is reached."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add a boundary example with T 8, R 25: attempts cost 1 (error), 7, 5, 5, so spent is 18 and the 4th trial does not start. Without the $1 it would be 17 and the trial would start.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "'The run cap is 25' and 'the run cap is 200' name no observable. For 200, a test needs scripted costs that reach the boundary.",
        "'No Harbor call' is ambiguous: preflight runs `harbor --version`.",
        "It is not stated whether the cap and price checks apply at --level smoke, which has no model trial."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Observe the default cap through the line that gives the spend and both caps, with scripted costs at level quick and full. Say 'refused before the preflight: no harbor, docker or git process, no run folder'. Add one row for --level smoke.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "`capped: {\"by\": \"time\", ...}` for a cycle exit 124 leaves the limit as an ellipsis: 3240 (CYCLE_TIMEOUT) or 3300 (WORK_LIMIT).",
        "The row 'Harbor cancels the trial all the same' does not say whether `capped` is set. If it is null, the record can have `pass` true with `completed` false, because AC-01 forces `pass` false only for capped trials. Under AC-07, AgentTimeoutError is a result, so this trial stays in the statistics.",
        "'With a reason' does not give the reason.",
        "The row 'the limits are compared' joins four constant comparisons and a behaviour (the smoke limit). The behaviour has no outcome stated, although the seam line names `smoke.check` with a hung fake."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Give the exact `limit` for 124. For the cancelled row, give `capped` and the record's `pass`. Split the smoke limit into its own row: 'SMOKE_TIMEOUT lowered to 1 and the oracle hangs -> check returns `<task>: oracle: harbor timed out after 1 s`, and the model trials keep TRIAL_TIMEOUT'. With the 60 s store read and the 120 s usage read, WORK_LIMIT + STOP_WAIT + 180 < 3600 requires STOP_WAIT < 120: write it. SMOKE_TIMEOUT (900 s) equals build 600 s + verifier 300 s (bench/tasks/plain-feature/task.toml:9,17), which leaves no time for the agent on a cold image: raise it or justify it.",
      "testable": false
    },
    {
      "ac": "AC-07",
      "issues": [
        "The rows overlap with no precedence. A cycle that exits 1 after PREFLIGHT OK with a 401 as the last record matches both 'the provider failed' and 'the cycle stopped short (3, or any other exit): none'.",
        "The provider row is not exhaustive. Status 404, or no status with a kind other than `server_error`, has no outcome.",
        "'The cycle ended 2 -> Claude Code is missing' is not what exit 2 means. template/.harness/bin/commands/many/cycle.py:60-68 returns 2 for usage errors and a refused mode, and line 107 returns the agent's own exit code, which may be 2.",
        "No row covers a readable result.json with no harness.json, an unreadable one, or one with no `error` key. The fake Harbor writes the last kind for every model trial (tests/fake_harbor.py:68-69), so every existing ab test depends on the answer.",
        "The reason passes through harness.json, which the agent can write, yet the AC promises 'never text from Harbor or the agent'. No row gives an `error` value outside the fixed set.",
        "`provider_error(texts)` gets only the file contents: usage.read_output drops the paths (bench/usage.py:111). 'The main session's last assistant record' is undefined across several files and subagent files."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "State 'the first matching row wins' and order the rows. Add a default: 'any other API error: none'. For exit 2, require the cycle's 'is not installed' text, or use a neutral sentence. Add rows: 'harness.json missing, unreadable, or without `error` -> none' (or a named reason), and '`error` is a string not in the set, or not a string -> <none or a fixed sentence>, and the string appears in neither the report, stdout nor the records'. Define the main session as records with isSidechain false, and 'last' as the latest timestamp over all the texts.",
      "testable": false
    },
    {
      "ac": "AC-08",
      "issues": [
        "The test needs to know that the first interrupt reached the grace wait before it sends the second. The fake ignores SIGTERM silently (tests/fake_harbor.py:84), so a timed guess would be flaky."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Have the lingering fake record the SIGTERM it receives in a file outside the run folder. Send the second interrupt only after that file appears, with TERM_GRACE long enough that SIGKILL can come only from the second interrupt. Check the credential by searching the run folder after the escaped writer's delay, as tests/test_bench_ab_ac05.py:243-248 does.",
      "testable": true
    },
    {
      "ac": "AC-09",
      "issues": [
        "Full-system only: no unit test can prove it. The outcome is stated and bounded, which is right.",
        "Where the test reads the exit code is not stated. It sees only the results folder.",
        "It does not check that the stop ended the model's work, only that the cost was recorded."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Name the file that holds the exit code, for example <run>/exit.txt as in tests/test_bench_real_ac07.py:157, and who writes it. State that no comparison table is expected, since the only pair is incomplete.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "AC-02, AC-03 and the existing no-result tests contradict each other until the spend of an attempt without a result.json is defined",
      "suggested_name": "test_an_attempt_without_a_result_counts_as_defined_against_the_run_cap",
      "target": "Terms: Spent / tests/test_bench_ab_ac12.py:50-72"
    },
    {
      "blocking": true,
      "missing": "AC-07 rows for an absent `error` key, a missing harness.json, and a hostile `error` string seen from outside (report, stdout, records)",
      "suggested_name": "test_an_unknown_error_value_is_never_repeated",
      "target": "bench/record.py::failure"
    },
    {
      "blocking": true,
      "missing": "no AC covers the cost_cap kwarg between ab's argv and harness_trial.run",
      "suggested_name": "test_the_agent_passes_the_cost_cap_as_a_number",
      "target": "bench/harbor_agents/harness.py::HarnessAgent"
    },
    {
      "blocking": true,
      "missing": "The sweep's grep result is incomplete. TRIAL_TIMEOUT is also patched in tests/test_bench_smoke_ac04.py:112 and tests/test_bench_ab_ac05.py:178 and 265. smoke_ac04 calls run_trial for the oracle with no timeout argument and expects 'harbor timed out after 1 s'. It breaks if run_trial picks SMOKE_TIMEOUT by agent, or binds the timeout as a default argument. Record both files, and either keep run_trial's default as TRIAL_TIMEOUT read at call time or add smoke_ac04 to allowed_paths.",
      "suggested_name": "test_a_hung_harbor_is_an_error_after_the_timeout (existing)",
      "target": "Scope sweep, first item"
    },
    {
      "blocking": true,
      "missing": "tests/test_bench_harness_ac05.py:29-31 asserts the exact no-model harness.json and is not in the sweep. It needs Docker, so a local run that skips it would hide the break. Record it as 'stays true: no new key in no-model mode'.",
      "suggested_name": "test_no_model_mode_passes_the_hidden_tests_with_no_credential (existing)",
      "target": "Scope sweep: harness.json's shape"
    },
    {
      "blocking": false,
      "missing": "With the retry, the second lingering attempt starts about 4 s in, so its escaped writer fires after the test's final check at start + 8 s. The test would stay green without checking the retry. Its waits must be re-planned, not only its contract.",
      "suggested_name": "test_a_timed_out_trial_leaves_no_credential_and_no_process (existing)",
      "target": "tests/test_bench_ab_ac05.py:166-197"
    },
    {
      "blocking": false,
      "missing": "a no-model Docker check, run where the other Docker tests run, that the real command ends a setsid process and one that ignores SIGTERM and leaves the container up. Today only the prototype shows it.",
      "suggested_name": "test_the_stop_command_ends_every_process_and_leaves_the_container_up",
      "target": "bench/harness_trial.py, the stop command"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/fake_harbor.py is in allowed_paths. The plan lists only the cost and the outcome per attempt. The fake always writes exception_type 'FakeError' (line 159) and no agent_execution.",
      "requirement": "fake Harbor: a cost per trial, an outcome per attempt, agent_execution present or absent, an exception type (AgentTimeoutError, VerifierTimeoutError), a SIGTERM marker for linger",
      "status": "INCOMPLETE"
    },
    {
      "notes": "UsageEnv (tests/bench_real_support.py:84-112) gives one fixed usage answer, blocks until cancelled and cannot block the persona. Extend it by subclass in the planned tests/bench_budget_support.py; no change to allowed_paths is needed.",
      "requirement": "recording env whose usage answer changes per read, and whose cycle, persona or resume exec ends on the stop command or never returns",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_ab_support.py:300-309, in allowed_paths. It needs the decision on `## Trials without a result`.",
      "requirement": "expected_report with the new sections",
      "status": "INCOMPLETE"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-102/stop-prototype.txt, provider-error.txt and harbor-errors.txt all open and support the claims made from them.",
      "requirement": "evidence cited by the plan",
      "status": "EXISTS"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md holds no item ids, as the plan says.",
      "requirement": "scope-sweep.md item results",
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

### 2026-12-12T20:18:21+00:00 — tdd-reviewer <!-- agent-json:49fbe49232 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "Non-blocking: `## Not started` has two opening lines, the shared 'The other version's trial...' sentence (Terms) and the 'Spent $...' line (AC-02). Their order is not stated, and expected_report compares the report exactly."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "State which line comes first.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-08",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-09",
      "issues": [
        "Full-system only: the opt-in run is its only proof."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "harness.json's `capped` is as agent-writable as `error`, and its `by` is printed in `## Capped trials` and stored in the record. AC-07 covers a hostile `error` value, but no row covers a malformed or hostile `capped` (not an object, or `by` not `cost` or `time`). I recommend adding one row before approval, for example: 'any other `capped` value -> treated as not capped, and its text is in neither the report, stdout nor the records'. It does not stop the written rows from being tested.",
      "suggested_name": "test_an_unknown_capped_value_is_never_repeated",
      "target": "bench/record.py::build and bench/ab.py's report (AC-01, AC-07)"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned in the scope sweep; tests/fake_harbor.py is in allowed_paths.",
      "requirement": "fake Harbor: default cost, agent_execution, exception types, an outcome per attempt, a SIGTERM marker",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned as a UsageEnv subclass in tests/bench_budget_support.py, which is in allowed_paths.",
      "requirement": "recording env with a usage answer per read, and with cycle, persona and resume execs that end on the stop or hang",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_ab_support.py is in allowed_paths.",
      "requirement": "expected_report with the three new sections",
      "status": "INCOMPLETE"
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

### 2026-12-12T21:06:42+00:00 — architecture-reviewer <!-- agent-json:075558ad03 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "review-focus.md R-01 governs the harness's layers (ADR-0005/0006, template/), not bench/: not reached. R-02: nothing private is named in the plan. R-03: the guard, Tier B and the hooks are not touched.",
    "ADR-0007 and NFR-91-04: no contradiction. CYCLE_TIMEOUT is the harness's own public setting (template/.harness/bin/commands/many/cycle.py:55), and the stop runs from the benchmark, outside the installed harness.",
    "bench/budget.py is worth a module: the PRD names the budget scheduler (projected spend vs cap) as a unit-test seam (work/prd/91-benchmark-v0.md:151). It is pure and imports nothing of bench. ab -> budget and ab -> usage (PRICES) point the right way. compare's `unfinished` is a plain flag, so compare learns nothing about budgets.",
    "NFR-91-02: the stop and the cost reads get no environment, so no credential. The plan keeps the closing read's redaction.",
    "Scope: every file the plan names is inside allowed_paths."
  ],
  "findings": [
    {
      "dimension": "requirements-traceability",
      "evidence": "The plan gives _Watch one background task that sleeps until the next read or the time limit, then reads the cost 'through the same transcript read as the closing one'. That read may take USAGE_TIMEOUT = 120 s (bench/harness_trial.py:68, 266). A read that starts just before WORK_LIMIT and hangs delays the time stop by up to 120 s. The end is then 3300 + 120 + 30 + 60 + 120 = 3630 s, past Harbor's 3600 s (bench/tasks/plain-feature/task.toml:13). AC-06 (line 139) promises 3510 s, and its arithmetic has no term for a read in flight or for the stop command's own duration. A slow container would bring back the case this ticket removes: Harbor fires first.",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:251",
      "remediation": "Make the time limit independent of the cost read: either a deadline that interrupts a read in flight, or a read timeout bounded by the time left to WORK_LIMIT. Give the stop exec its own timeout, inside the STOP_WAIT budget. Add to AC-01/AC-06 tests a cost read that hangs across WORK_LIMIT.",
      "severity": "MAJOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "'The watch is ended first, then the store copy and the usage read' does not say how it is ended when a stop is in flight. The stop repeats kill(-1) three times, a second apart (line 233). The first kill makes the waiting exec return, so the model part can end while the second and third kills are still due. If the watch is ended by cancelling it, only the docker client ends and the command goes on in the container (evidence/WF-102/harbor-errors.txt:17). The remaining kill(-1) calls then SIGKILL the store copy and the usage read, which run in the same container. The result is a capped trial with no signals.jsonl, no cost, and a spend counted at the trial cap. If the stop is cancelled before its first kill, nothing is stopped at all.",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:256",
      "remediation": "Define two ways to end the watch. Not capped: cancel it and await it (a read in flight is dropped, capped stays null). Capped: never cancel the stop; await its completion, bounded by its timeout, before the first closing read. The same rule must hold when Harbor's cancellation arrives during the stop. Test the order: no closing exec starts before the stop exec has returned.",
      "severity": "MAJOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "The plan (line 254) says drive 'sees an exception and returns its counts', so simulated_human.py is unchanged. This does not produce the `human` AC-01 requires (completed false, reason 'stopped at its cap'). (a) An exception in the persona or a resume becomes 'persona error: ...' (line 208) or 'resume failed: ...' (line 226). (b) drive also calls env.exec directly for the status (165), the store (150) and h signal resolve (211), outside _Watch.exec. A cap during one of them is not an exception: the kill gives 'stopped without a question' (195) or 'resolve failed: exit ...' (214), and a status read that finished just before the cap gives completed: true (191-192) beside a set `capped`. (c) The cycle has no drive around it, so a cap there needs its own path. The plan names no owner for the final `human`. Those direct execs also have no timeout and are not bounded by STOP_WAIT.",
      "location": "bench/simulated_human.py:191",
      "remediation": "State in the plan that harness_trial.run owns the final `human`: after the watch is over, when `capped` is set, it builds the result from drive's counts and answers (or the zero form for the cycle) with completed false and the one fixed reason, whatever drive returned. Decide and state the case where the ticket was already in_review when the cap fired (Terms, line 28: a trial that ended by itself is not capped). Bound drive as a whole by STOP_WAIT, or hand it an env whose execs return a failed result once capped, since drive does not catch an exception from its direct execs. Add a test with the cap during a status, store or resolve exec.",
      "severity": "MAJOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "The cancellation semantics of _Watch.exec are not designed, although the Impact Analysis (line 235) names them a risk. Today the exec is awaited directly, so Harbor's single cancellation (evidence/WF-126/harbor-agent-timeout.txt:25) reaches it. To be woken by the watch, the exec must become a separate task waited on beside an event. Cancelling a wait of that kind does not necessarily cancel the inner task, which would leave the exec and the watch running beside the closing reads. There are also now two sources of cancellation, the watch at STOP_WAIT and Harbor. They need opposite outcomes: the first must become an ordinary exception (drive catches only Exception, simulated_human.py:207 and 225; AC-01 says run returns without raising), the second must propagate (AC-06, line 138).",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:253",
      "remediation": "Add these rules to the plan: an outer cancellation cancels and awaits the inner exec and the watch, then propagates; a watch-driven cancellation is turned into an ordinary exception and never leaves as CancelledError; the first cap set wins, so a later cancellation or exit 124 does not overwrite it. Test Harbor's cancellation both before a cap and during STOP_WAIT, and assert that no task is left.",
      "severity": "MAJOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "When Harbor cancels the trial, the plan only sets `capped` and lets the cancellation go on. The cancelled exec ends the docker client, while the agent goes on in the container (evidence/WF-102/harbor-errors.txt:17). It can spend after the closing usage read and change files while the verifier runs (environment_mode = shared, bench/tasks/plain-feature/task.toml:10). This is the first risk the plan lists (line 233), left open on this path.",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:272",
      "remediation": "Run the same bounded stop before the closing reads on the cancellation path, or record in the handoff why this rare path is accepted.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "harness_trial -> record is acceptable: record imports only scrub and simulated_human (bench/record.py:30-31), so there is no cycle, and the consumer owning the format its producer writes is already the rule here (bench/compare.py:6). But the plan places only the sentences. The `capped` shape and its `by` words, written by harness_trial and validated by record and ab (AC-07, line 164), have no named owner, and neither does the reason 'stopped at its cap'.",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:275",
      "remediation": "Give record the whole vocabulary of harness.json's two new keys (the error sentences, the `by` words and the check that a `capped` value is valid). harness_trial imports only those names, and ab reads the validated value from record, never from harness.json.",
      "severity": "MINOR"
    },
    {
      "dimension": "single-responsibility",
      "evidence": "_trials already runs the trials, prints their lines and forms the pairs, and returns (sides, dropped). The plan adds the budget check, the retry, the classification, the spend and three outcome lists to it (lines 259-267), and _report must render them in order with each trial in at most one list.",
      "location": "bench/ab.py:154",
      "remediation": "Separate one trial's handling (attempt, classify, retry, outcome) from the schedule loop, and return one outcome per scheduled trial, from which the pairs, the report's sections and `unfinished` are all derived.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "AC-07 rows 5 and 6 count a failed preflight and a cycle that did not start as errors, not results. If version B itself breaks its preflight, all its pairs leave the statistics and the comparison hides the regression, showing it only under `## Errors`. The ACs are approved and the list is visible, so this is not a finding; the owner may want to confirm it against the Terms ('not the harness's work').",
    "The plan does not say what happens when the stop command itself fails (non-zero exit, or no reply). The agent controls the container, so python3 there may be replaced. Consider recording that the stop was not confirmed.",
    "_read_usage returns only the summary (bench/harness_trial.py:260-278), but usage.provider_error needs the raw texts. The plan does not say how they reach it without a second transcript read (line 256: once each).",
    "Each poll re-reads and re-parses every transcript in the host's event loop, up to usage.TOTAL = 256 MB (bench/usage.py:57). Both versions pay the same, but a large transcript could delay the watch's own timers. Not measured."
  ],
  "verdict": "REVISE"
}
```

### 2026-12-12T21:07:38+00:00 — architecture-reviewer <!-- agent-json:87b73e468e -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "Unchanged from the first review: no conflict with ADR-0007, ADR-0005/0006 or NFR-91-04; bench/budget.py is worth a module (work/prd/91-benchmark-v0.md:151); harness_trial -> record is an acceptable direction with no cycle; the stop and the cost reads carry no credential; every planned file is inside allowed_paths."
  ],
  "findings": [
    {
      "dimension": "requirements-traceability",
      "evidence": "The revision is not in the file. I read lines 244-288 twice in this round, and the Plan has the same text I reviewed the first time. It has no numbered rules, no `human` item, no Outcome and no mention of parsing off the event loop. A search of the WF-102 files under work/ for 'rule 1-6', 'never cancelled', 'Outcome', 'to_thread' and 'off the event loop' finds nothing, and no other file in the repository mentions _Watch or STOP_WAIT. The message's summary is not the plan, so I cannot approve from it: the implementer and the later gates read this file. The findings below stand against the text on disk.",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:244",
      "remediation": "Save the revised Plan section to the handoff (the edit may have been refused, lost, or made in another checkout), then ask for the re-review.",
      "severity": "MAJOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "Still stands. One background task sleeps and reads in sequence, and a read may take USAGE_TIMEOUT = 120 s (bench/harness_trial.py:68, 266). A read that hangs across WORK_LIMIT moves the end to 3300 + 120 + 30 + 60 + 120 = 3630 s, past Harbor's 3600 s (bench/tasks/plain-feature/task.toml:13) and against AC-06's 3510 s (line 139).",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:251",
      "remediation": "Write the rule that WORK_LIMIT bounds a read in flight, and give the stop exec its own timeout inside the STOP_WAIT budget. Test a cost read that hangs across WORK_LIMIT.",
      "severity": "MAJOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "Still stands. 'The watch is ended first' does not say what happens to a stop in flight. The stop repeats kill(-1) for about two seconds (line 233), and a cancelled exec ends only the docker client (evidence/WF-102/harbor-errors.txt:17), so the remaining kills can SIGKILL the store copy and the usage read.",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:256",
      "remediation": "Write the rule that the stop is never cancelled and is awaited, within a bound, before any closing exec, also when Harbor's cancellation arrives during it. Test that order.",
      "severity": "MAJOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "Still stands. drive turns exceptions into 'persona error: ...' and 'resume failed: ...' (bench/simulated_human.py:208, 226), not AC-01's 'stopped at its cap', and its direct execs (lines 150, 165, 211) go around _Watch.exec. The plan names no owner for the final `human`.",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:254",
      "remediation": "Write that `run` owns the final `human` when capped, and how drive's direct execs are covered. If drive gets the watch as its env, those execs must return a failed result once capped, not raise: drive has no handler around lines 191, 193 and 211, so an exception there leaves drive and loses the answers and counts AC-01 says are kept.",
      "severity": "MAJOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "Still stands. The plan does not separate the watch's own cancellation of an exec (which must become an ordinary exception, since drive catches only Exception) from Harbor's (which must propagate, AC-06 line 138). It does not say that an outer cancellation also ends the inner exec, or that the first cap set wins.",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:253",
      "remediation": "Write these cancellation rules. Test Harbor's cancellation before a cap and during STOP_WAIT, and assert that no task is left.",
      "severity": "MAJOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "Still stands. On Harbor's cancellation the plan only sets `capped`. The agent goes on in the container (evidence/WF-102/harbor-errors.txt:17), beside the closing read and the verifier.",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:272",
      "remediation": "Write that the bounded stop also runs on this path, before the closing reads.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "Still stands. Only the error sentences are placed in record. The `by` words, the `capped` shape check and the fixed `human` reason have no named owner.",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:275",
      "remediation": "Write that record owns the whole vocabulary of the two new keys, and that ab reads the validated value from record.",
      "severity": "MINOR"
    },
    {
      "dimension": "single-responsibility",
      "evidence": "Still stands. The budget check, the retry, the classification and the pairing are all still planned inside ab._trials.",
      "location": "work/handoffs/harness/WF-102-bench-budget-caps.md:266",
      "remediation": "Write the one-Outcome-per-scheduled-trial design, with the pairs, the report's sections and `unfinished` derived from it.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Judged from the message's summary only, not from a plan text: the described answers go in the right direction for every earlier finding, and I see no conflict with the ADRs. They could clear the MAJOR findings once written, subject to the next two points.",
    "'Already-completed means not capped' needs an exact rule: which observation decides it (drive returned completed, or a status read after the stop), and that `capped` is then null although a stop ran. It must not apply to AC-06's Harbor-cancellation row, which requires `capped` set and completed false.",
    "'Drive gets the watch as its env': the plan should say whether h signal resolve is refused once capped, so that no answer is added after the stop (AC-01 keeps only the answers already given).",
    "Still open from the first review, and not mentioned in the message: what is recorded when the stop command itself fails or does not reply; and whether a version that breaks its own preflight should leave the statistics as an error (AC-07 rows 5 and 6, already approved)."
  ],
  "verdict": "REVISE"
}
```

### 2026-12-12T21:08:04+00:00 — architecture-reviewer <!-- agent-json:c9d4b07bde -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "Basis: the Plan now on disk (work/handoffs/harness/WF-102-bench-budget-caps.md:244-303). This verdict replaces my previous one, which judged the old text. All four MAJOR and three MINOR findings of the first review are answered in the file.",
    "Rule 2 checked against bench/simulated_human.py. Exit 137 with no output ends drive with its counts kept from every exec: status gives None (165-169), then the store gives [] (150-152) and drive returns at 195; resolve returns at 214; the persona's non-zero exit becomes an exception caught at 207; a resume returns at 229. No direct exec raises because of the cap.",
    "Timing checked: the read is bounded by the time left to WORK_LIMIT (rule 3), and the stop and the wait for the exec share STOP_WAIT (rules 2 and 5). AC-06's 3510 s therefore holds. On Harbor's cancellation, 600 + 3600 + 30 + 180 + 300 = 4710 s stays under TRIAL_TIMEOUT 5400.",
    "Boundaries: harness_trial -> record stays acyclic and is limited to the vocabulary record owns. bench/budget.py is the PRD's budget scheduler seam (work/prd/91-benchmark-v0.md:151) and imports nothing of bench. One Outcome per scheduled trial keeps ab's loop to scheduling.",
    "No conflict with ADR-0007 or NFR-91-04: the installed harness is not changed, and CYCLE_TIMEOUT is its own public setting. ADR-0005/0006 and R-01 do not govern bench/. R-02 and R-03 are not touched. The stop and the cost reads carry no credential (NFR-91-02). Every planned file is inside allowed_paths."
  ],
  "findings": [],
  "uncertain": [
    "Exit 124 sets `capped` without a stop, while rule 5 says 'Capped: the stop is awaited'. Read it as 'a stop in flight is awaited, otherwise the watch is cancelled'; taken literally, the watch would go on until WORK_LIMIT.",
    "Harbor's cancellation during drive: AC-06 (line 138) asks for the zero form of `human`, but line 268 says zeros only 'when drive never ran'. A cancelled drive returns no counts, so the zero form is the natural result. Make the AC-06 test use a cancellation during a resume as well as during the cycle.",
    "A parse moved to a thread cannot be cancelled. If it is in progress when the watch ends, its result must be ignored, so that it cannot set `capped` afterwards.",
    "AC-07 rows 5 and 6 (approved): a version that breaks its own preflight leaves the statistics as an error and shows only under `## Errors`. This is for the owner to know and does not block the plan."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-12T21:27:47+00:00 — tdd-reviewer <!-- agent-json:6d8302434b -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "RED helper defect: the log writes ('end', 'stop') in a `finally`, so a CANCELLED stop looks the same as one that returned. An implementation that cancels the stop when the held exec returns, then does the closing reads, passes check_stopped. It also passes HarborCancels.check, including test_during_the_stop_the_first_cap_is_kept, because the stop count stays 1 and the closing reads come after the cancellation. Plan rule 5 ('the stop is never cancelled'), the MAJOR finding of the architecture review, is therefore not proved. Fix: log ('cancelled', kind) on CancelledError and ('end', kind) only on a normal return, or set a flag after the stop's sleep and assert it. In HarborCancels.check, also assert that the closing usage read starts after the stop's end; only 'test -f' is checked today.",
      "suggested_name": "test_the_stop_is_never_cancelled",
      "target": "tests/bench_budget_support.py:56-62 (BudgetEnv.exec), used by test_bench_budget_ac01.py:34-38 and test_bench_budget_ac06.py:81-83"
    },
    {
      "blocking": true,
      "missing": "RED helper defect: the 7.99 Examples row passes on a wrong threshold. test_under_the_cap_nothing_is_stopped holds no exec and the fake answers at once, so the trial normally ends before the first 0.02 s poll: 7.99 is seen only by the closing read. test_at_the_cap_during_the_cycle has 7.99 in its list, but an implementation that stops at 7.99 still passes, because the closing read then gives 8.0 and env.reads is not asserted. Fix: assert env.reads == 4 in the cycle test (1.0, 7.99, 8.0 and the closing read), or hold the cycle over several 7.99 reads.",
      "suggested_name": "test_a_read_of_7_99_while_the_cycle_runs_stops_nothing",
      "target": "tests/test_bench_budget_ac01.py:41-55"
    },
    {
      "blocking": true,
      "missing": "RED negative claim that cannot fail: test_without_a_cost_cap_no_cost_is_read_while_it_runs holds no exec, so the trial is normally over before any poll is due. env.reads == 1 then holds even for an implementation that polls without a cap. Fix: keep an exec running for many COST_POLL intervals. The cheapest place is test_bench_budget_ac06.py:45-47 (cost_cap=None, the cycle held for about 3 s): assert env.reads == 1 there.",
      "suggested_name": "test_without_a_cost_cap_a_long_cycle_reads_no_cost",
      "target": "tests/test_bench_budget_ac01.py:146-151"
    },
    {
      "blocking": true,
      "missing": "Two rules of Spent have no sensitive test. (a) An agent that never started counts 0. If each BUILD_FAILED counted 8, spent would be 16, 16.5, 17 and the last trial would still start at 17 + 8 = 25: five calls and the same report. (b) An attempt with no readable result.json counts the trial cap. The only such run ({'no_result': True}, then BUILD_FAILED) gives the same result if it counts 0. Fix with costs at the boundary. (a) [BUILD_FAILED, BUILD_FAILED, *costs(8, 8, 1)]: all 4 trials start (5 calls) only when the failures count 0. (b) [{'no_result': True}, *costs(0.5, 8, 1)]: spent is 17.5 and the 4th trial does not start; counted as 0, it would.",
      "suggested_name": "test_a_failed_build_counts_nothing_as_spent / test_an_attempt_with_no_result_counts_the_trial_cap",
      "target": "tests/test_bench_budget_ac03.py:15-40 (Terms: Spent; AC-03 row 1 'cost 0')"
    },
    {
      "blocking": true,
      "missing": "The precedence ('the first matching row winning') is not proved for capped trials. test_a_capped_trial_is_a_result has no API error in its transcripts and no exit 1 or 2, so `error` is null even without the `capped` check. Without that check, a capped trial whose last record is a 529 would be retried, which spends money. Fix: give that trial a closing read that ends in api_error(T2, 529) with a cost at the cap. Also add the row 2 case to Failure: AgentTimeoutError and VerifierTimeoutError with harness.json's `error` set to 'the provider failed' must give None. Today harness.json has no `error` there.",
      "suggested_name": "test_a_capped_trial_that_ends_on_a_provider_error_is_a_result / test_a_timeout_wins_over_the_trials_own_error",
      "target": "tests/test_bench_budget_ac07.py:115-120 and 137-157"
    },
    {
      "blocking": false,
      "missing": "RED helper defect: the fake ignores timeout_sec. Harbor ends an exec past it with RuntimeError('Command timed out after …'), so the HANG read never ends in the fake. A correct implementation that bounds the read by passing timeout_sec=min(USAGE_TIMEOUT, time left) (one reading of rule 3) would hang to the 30 s guard and fail test_a_cost_read_that_hangs_does_not_delay_the_limit. Fix: make HANG, `never` and a slow stop raise that RuntimeError after timeout_sec when one is given. Otherwise state in the docstring that the bound must be the trial's own.",
      "suggested_name": "BudgetEnv honours timeout_sec",
      "target": "tests/bench_budget_support.py:64-89"
    },
    {
      "blocking": false,
      "missing": "No test has a stop command that outlasts STOP_WAIT (stop_takes > stop_wait), so rule 5's bound on the stop is unproved. Also, the 0.5 s lower bound is measured from before the trial's setup (git archive, export). On a slow host the setup alone can take 0.5 s, so the assertion would hold even if the exec were cancelled at once. Measure from the stop's start instead.",
      "suggested_name": "test_a_stop_command_that_hangs_is_given_up_after_stop_wait",
      "target": "tests/test_bench_budget_ac01.py:103-110"
    },
    {
      "blocking": false,
      "missing": "Besides test_bench_ab_ac12.py, this assertion still pins the old contract: the cycle's environment is exactly {ANTHROPIC_MODEL, PERMISSION_MODE}. A correct AC-06 adds CYCLE_TIMEOUT and breaks it. The handoff's allowed_paths note says so, but the RED diff does not change it. Change it with AC-06.",
      "suggested_name": "test_no_auth_mode_forwards_no_credential (existing)",
      "target": "tests/test_bench_ab_ac05.py:360"
    },
    {
      "blocking": false,
      "missing": "After AC-03 the lingering base trial runs twice. The second attempt's escaped writer fires after the final check at start + 8 s, so the test would stay green without checking the retry. The scope sweep says the wait moves, but the RED diff does not move it. The pidfile is also overwritten by the retry, so only the second process group is checked. Change it with AC-03: wait past the second writer and check both attempts.",
      "suggested_name": "test_a_timed_out_trial_leaves_no_credential_and_no_process (existing)",
      "target": "tests/test_bench_ab_ac05.py:166-197"
    },
    {
      "blocking": false,
      "missing": "'The option named' is nearly vacuous: argparse prints its usage line, which lists every option, before the error. assertIn('--trial-cap', err) therefore passes when the message names the other option. Check only the last line of stderr.",
      "suggested_name": "test_a_cap_that_is_not_a_positive_amount (existing)",
      "target": "tests/test_bench_budget_ac05.py:38-48"
    },
    {
      "blocking": false,
      "missing": "RED helper defect: for a failure with no status the fixture leaves `apiErrorStatus` out, but the recorded transcript has `\"apiErrorStatus\": null` (evidence/WF-102/provider-error.txt:13). An implementation that tests for the key's presence passes here and misses a real network failure. Always write the key; keep one case without it.",
      "suggested_name": "test_the_statuses_of_a_provider_failure (existing)",
      "target": "tests/test_bench_budget_ac07.py:16-24"
    },
    {
      "blocking": false,
      "missing": "The wait for 'sleep 502' matches the bash -c command line that holds the script's text, so it can end before the trap is set and the two sleeps run. The stop may then be tested against a process that does not ignore SIGTERM yet. Match whole command lines ('sleep 501' and 'sleep 502' as lines of their own, stripped).",
      "suggested_name": "test_the_stop_command_ends_every_process_and_leaves_the_container_up (existing)",
      "target": "tests/test_bench_budget_ac01.py:221-232"
    },
    {
      "blocking": false,
      "missing": "`two_pauses` is never called. Remove it.",
      "suggested_name": "",
      "target": "tests/test_bench_budget_ac01.py:57-61"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_budget_support.py:56-89. The `short` patching is sound if the implementation reads the constants at call time, and so is the string patch of `short` at test_bench_budget_ac01.py:117. The no-task-left check and cancelled_trial's shield and wait_for are also sound.",
      "requirement": "BudgetEnv: a log that tells a returned exec from a cancelled one, and execs that honour timeout_sec",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/fake_harbor.py:90-192. I found no defect. The marker's handler is installed before the pidfile is written, so AC-08's two interrupts are ordered.",
      "requirement": "fake Harbor: cost, agent_started, exception_type, outcome per model call, SIGTERM marker",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_ab_support.py:242-334. `dropped=` is gone. Its only callers are test_bench_ab_ac12.py:48,57,72, which now fail with a TypeError until AC-03 updates them.",
      "requirement": "expected_report with the three sections, and ctrl_c",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-102/traces/red.txt lists FAIL lines for all nine files and no ERROR lines. It was being rewritten while I read it; the last read was complete. Every TheStop, TimeLimit and HarborCancels test that runs a trial fails at budget_mod's guard for missing names, so the trace does not exercise BudgetEnv. I judged those helpers by reading; I ran nothing.",
      "requirement": "proof of RED",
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

### 2026-12-12T21:29:28+00:00 — tdd-reviewer <!-- agent-json:b63db1913d -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Left for GREEN as you stated: the exact cycle environment {ANTHROPIC_MODEL, PERMISSION_MODE} must gain CYCLE_TIMEOUT with AC-06. Until then a correct AC-06 makes this existing test fail.",
      "suggested_name": "test_no_auth_mode_forwards_no_credential (existing)",
      "target": "tests/test_bench_ab_ac05.py:360"
    },
    {
      "blocking": false,
      "missing": "Left for GREEN as you stated, with AC-03: this test stays green without checking the retry, so no failure will remind you to change it. The final wait must pass the second attempt's escaped writer. The retry also overwrites the pidfile, so each attempt's process group needs its own check.",
      "suggested_name": "test_a_timed_out_trial_leaves_no_credential_and_no_process (existing)",
      "target": "tests/test_bench_ab_ac05.py:166-197"
    },
    {
      "blocking": false,
      "missing": "Left for GREEN as you stated, with AC-03: these calls still pass `dropped=` to expected_report, which no longer takes it, so they raise a TypeError until then.",
      "suggested_name": "FailedTrial (existing)",
      "target": "tests/test_bench_ab_ac12.py:48,57,72"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_budget_support.py:58-71. timeout_sec is now applied literally and `short` sets STOP_WAIT to 0.5 to 2 s, so an implementation that truncates it with int() would give the stop 0 seconds and fail. Pass the value as it is, or round it up.",
      "requirement": "BudgetEnv: a log that tells a returned exec from a cancelled or timed-out one, and execs that honour timeout_sec",
      "status": "EXISTS"
    },
    {
      "notes": "All five fixes are in the files. (1) Cancelled stop: bench_budget_support.py:64-70, test_bench_budget_ac01.py:34 and test_bench_budget_ac06.py:82-87. (2) 7.99: test_bench_budget_ac01.py:55. (3) No cost cap: test_bench_budget_ac06.py:47-48. (4) Spend boundaries: test_bench_budget_ac03.py:35-46; I recomputed both sums and each test tells the right rule from the wrong one. (5) Precedence: test_bench_budget_ac07.py:119-135 and 158-160. The non-blocking points on the new files are fixed too.",
      "requirement": "the five blocking findings of the previous round",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-102/traces/red.txt is regenerated with the new tests (18 in ac01, 6 in ac03): exit 0, every file fails, no ERROR line. The tests that run a trial against BudgetEnv still stop at budget_mod's guard for missing names, so BudgetEnv has not yet run in a trial. I judged it by reading and ran nothing.",
      "requirement": "proof of RED",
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

### 2026-12-13T10:41:01+00:00 — architecture-reviewer <!-- agent-json:26a05055e9 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "Method: judged by reading the diff and the files at HEAD. I ran no test.",
    "Rule 1 (one way in) holds. The cycle, the persona and the resumes go through watch.exec (bench/harness_trial.py:550, 557, 562), and drive gets the watch as its env (572), which covers its status, store and resolve execs. simulated_human.py is not in the diff.",
    "Rule 2 (a stop is an ordinary failed result) holds. Once capped, exec starts nothing and returns 137 with no output (harness_trial.py:417-428). An exec in flight is waited for until STOP_WAIT after the cap, then cancelled and awaited by _end. With that result every path of drive returns its counts (simulated_human.py:191-229).",
    "Rule 3 (the time limit does not wait for a read) holds. The read and the parse share one timeout bounded by the time left (harness_trial.py:395), and the parse runs in a thread (398). A late parse cannot set `capped`, because its awaiting task is already cancelled.",
    "Rule 4 (the first cap wins) holds: cap() does nothing once `capped` is set (harness_trial.py:404).",
    "Rule 5 (ending the watch) holds. close() cancels only the watching task and then waits for the stop (harness_trial.py:430-434). The stop is bounded by STOP_WAIT (412), and both closing reads come after close() (582-587). Exit 124 also starts the stop (570).",
    "Rule 6 (Harbor's cancellation) holds. A cancellation in work() or in the first close() sets `capped` by time with limit null unless one is set, runs or awaits the stop, does the closing reads and propagates (harness_trial.py:575-594). The close() inside the try is what lets a cancellation during the stop still reach the closing reads.",
    "`run` owns the final `human`: _ended (harness_trial.py:437-444) applies the one completed exception and keeps drive's counts and answers.",
    "The revision (the stop spares the container's own processes) holds. The list is taken before the agent's first exec (harness_trial.py:547), kept on the host, checked against a strict pattern before it reaches a command line (355), and identified by PID and start time. PID 1 is always spared (115). The cause in evidence/WF-102/cap-run/container-gone/diagnosis.md matches the fix, and cap-run/green/harness.json shows a cost cap at $0.53 with the closing read intact.",
    "Module ownership matches the dependency map, by the import lines under bench/. There is no cycle. harness_trial uses only record's vocabulary names. ab reads `capped`, `failure` and `cost` from record, never from harness.json. budget imports nothing of bench, and compare learns only a plain `unfinished` flag.",
    "ab's structure follows the plan: one Outcome per scheduled trial (ab.py:185-222), with the pairs, the report's sections and `unfinished` derived from the outcomes. fits() is asked before the first attempt (233) and before the retry (213).",
    "ADR-0007: no contradiction. Both versions get the same caps and limits, a left-out trial removes its pair from both sides, and the harness under test is not modified (also NFR-91-04): CYCLE_TIMEOUT is its own public setting (template/.harness/bin/commands/many/cycle.py:55). ADR-0005, ADR-0006 and R-01 do not govern bench/.",
    "R-02: I saw nothing from private/ in the diff. R-03: the guard, Tier B and the hooks are not touched. NFR-91-02: the listing, the stop and the cost reads get no environment, so no credential.",
    "Scope: every file in the diff is inside allowed_paths."
  ],
  "findings": [
    {
      "dimension": "requirements-traceability",
      "evidence": "A capped trial gets `pass` False whatever its hidden tests say. FR-91-08 (work/prd/91-benchmark-v0.md:55) still says a trial passes when all its hidden tests pass, with `completed` reported separately. The owner approved the deviation (handoff, 'Points settled at the approval', 1) and the record.py docstring states it, but the requirement register now contradicts the code. This is document drift, not a code defect.",
      "location": "bench/record.py:372",
      "remediation": "Amend FR-91-08 (or FR-91-15) to say that a trial stopped at a cap counts as neither passed nor completed. The PRD is outside this ticket's allowed_paths, so do it as a follow-up.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "The watch fails open on an unexpected exception. _cost catches only TimeoutError (harness_trial.py:399), so any other exception from the parse would end the watching task silently, and with it both the cost cap and the time limit. I found no input that causes this: summarize and read_output turn malformed transcripts into skips or fixed errors. The cycle's, the resume's and Harbor's own limits would remain. Treating any failed read as 'no cost' would make the time limit independent of the parser.",
    "WORK_LIMIT counts from the start of run, but the watch exists only after the setup steps (harness_trial.py:547), and those execs have no timeout (290-291). A setup step that hangs ends at Harbor's AgentTimeoutError, which record.failure classes as a result (record.py:236), although the cause is infrastructure. This follows approved AC-07 row 2. I found no evidence that it happens.",
    "The cost cap cannot act while the cost is unknown. One message from an unpriced model makes the whole cost null (usage.py:250-252), so only the time limit holds, and the run then counts the trial cap even if more was spent. check_caps covers only the --model value (ab.py:112), not models the harness's subagents choose: the green run also used claude-opus-5-5, which is priced. AC-01 accepts an unreadable cost.",
    "AC-07 rows 5 and 6 are approved, but the owner should know that a version which breaks its own preflight leaves the statistics as an error and shows only under `## Errors`, not as a worse verdict.",
    "bench/harness_trial.py is now about 600 lines and holds the install steps, the host's install check, the transcript read, the in-container process script and the watch. The approved plan places the watch there, so this is not a finding. If WF-103 or WF-110 adds to it, the watch and its process script are the natural part to split out."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-13T10:41:09+00:00 — security-reviewer <!-- agent-json:39b84c9a75 -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": null,
      "dimension": "isolation",
      "evidence": "The cost cap fails open when any model in the transcripts has no price. usage.summarize returns cost_usd null as soon as one message names an unpriced model (bench/usage.py:250-252), and the watch then skips the comparison on every later read, even if the priced part alone is over the cap. One forged transcript line is enough to do this. It can also happen without hostility: ab.check_caps refuses only an unpriced main model (bench/ab.py:120), but the harness under test picks its subagents' models. The green cap run, pinned to sonnet, also used claude-opus-5-5 (evidence/WF-102/cap-run/green/harness.json:30). The run budget then counts only the trial cap (bench/budget.py:38), whatever was really spent. This is P3, not P2: approved AC-01 says 'unreadable or missing: nothing is stopped', and WORK_LIMIT (3300 s) still bounds each trial.",
      "location": "bench/harness_trial.py:387",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Have summarize also return the priced part as a lower bound, and cap when that bound reaches cost_cap. Keep cost_usd null for the record. Optionally count max(trial cap, lower bound) as spent. Add a test with one unpriced message beside priced usage over the cap.",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "isolation",
      "evidence": "The cost can be understated and still look like a known number, so neither the trial cap nor the run cap reacts. (1) The watch drops the skipped-files list ('texts, _, _'). A transcript over PER_FILE or replaced by a link (bench/usage.py:80-91) therefore lowers the cost instead of making it unknown. The closing read prices the trial the same way. (2) No high-water mark is kept: an agent that deletes or truncates its transcripts lowers the next reading, and the closing read reports the low value that bench/ab.py:211 adds to the spend. (3) Only ~/.claude/projects/-app is read (line 91), so a session started from another folder is not counted. The agent is root in the container, so in-container metering can never be fully trusted. WORK_LIMIT and the finite schedule, with one retry per trial, remain the hard bounds.",
      "location": "bench/harness_trial.py:396",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Keep the highest cost seen on the host in _Watch, and report at least that value to Harbor's context. Treat a read with skipped transcripts as a lower bound, not as the cost. Consider reading all of ~/.claude/projects: the persona saves no session, so it would not be counted.",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "isolation",
      "evidence": "The stop runs only when the trial is capped or cancelled. When the cycle and the simulated human end by themselves, watch.close() cancels the watch and kills nothing. A process the agent left in its own session goes on through the closing reads and the verifier. It can keep spending after the final cost read. It can also rewrite the bind-mounted harness.json after the last _record (line 593), including the new `capped` and `error`. The effect is limited: record.failure and record.capped accept only fixed words, a forged error is listed in the report (accepted in AC-07), and the container is removed after the verifier.",
      "location": "bench/harness_trial.py:577",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Run the same bounded stop, without setting `capped`, before the closing reads on every ending, or record in the handoff that this is accepted. AC-01's 'nothing is stopped' row and its tests would need to allow for it.",
      "severity": "P3"
    },
    {
      "data_at_risk": "CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY, in the environment of a leftover container",
      "dimension": "data-protection",
      "evidence": "A second Ctrl-C now sends SIGKILL to Harbor at once, which correctly ends the host process that holds the credential. The watch lives in that process, so both caps end with it. If Harbor had not yet removed its container, the agent goes on there with the credential in its environment, bounded only by h cycle's own CYCLE_TIMEOUT (3240 s) or, during a resume, by its turn cap. The user is told nothing. The leftover container is an accepted residual (WF-101, and point 4 of 'Points settled at the approval' in the WF-102 handoff). What is new is that two key presses now reach it without the 60 s grace. It does not leak into the results: the trial's folders are removed and the run folder is scrubbed.",
      "location": "bench/smoke.py:109",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "When the stop ends in SIGKILL, print one fixed line to stderr saying that a trial container may still be running and spending, and to check `docker ps`. Include no value from the environment.",
      "severity": "P3"
    }
  ],
  "sast_triage": [],
  "verdict": "PASS"
}
```

### 2026-12-13T10:41:36+00:00 — tdd-reviewer <!-- agent-json:86cfd9581f -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "deletion-insensitive: tests/test_bench_budget_ac06.py::test_during_the_stop_the_first_cap_is_kept stays green without bench/harness_trial.py:577. That test holds the cycle with never=True, so Harbor's cancellation lands in _Watch.exec, never in close(). Line 577 exists for the other case: the stop has already ended the exec, and the cancellation arrives while close() waits for the stop's later kills. Without the line, the CancelledError leaves the finally block at line 582. The store copy, the usage read and the last _record are then skipped, so harness.json has no capped, human or usage. That breaks the AC-06 row 'Harbor cancels the trial all the same' and plan rule 6. The code is right; only the proof is missing. Suggested setup: BudgetEnv([8.0], hold=CYCLE, stop_takes=0.5) with never=False, cancelled about 0.1 s after env.stopped, then the same HarborCancels.check.",
      "suggested_name": "test_a_cancellation_while_the_watch_closes_keeps_the_cap_and_the_closing_reads",
      "target": "bench/harness_trial.py:577 (the watch.close() inside the try of run)"
    },
    {
      "blocking": true,
      "missing": "deletion-insensitive: every TimeLimit test stays green if the deadline is computed at line 547, after the setup, instead of at line 498. AC-06's Given says '3300 s from the start of run', and the 3510 s sum only stays under Harbor's 3600 s because the setup is inside it. The tests allow LIMIT + 3 s (tests/test_bench_budget_ac06.py:25 and :55) and the setup takes far less than 3 s with the fake env, so they cannot tell the two apart. Suggested setup: make one setup exec (for example the install step) take about 2 s with work_limit=3, and assert the stop starts within about 1.5 s of the cycle's start.",
      "suggested_name": "test_the_setup_counts_in_the_time_limit",
      "target": "bench/harness_trial.py:498 (deadline = start of run + WORK_LIMIT)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: test_at_the_cap_during_the_simulated_humans_own_execs stays green without the 'if self.capped is None' guard at line 418. With the cap during the status exec, drive goes on to read the store. Without the guard that exec really starts, and check_stopped (tests/test_bench_budget_ac01.py:32) looks only for CYCLE, PERSONA, RESUME and RESOLVE. Adding STORE and STATUS to that tuple proves it. Separately, deleting line 563 alone also stays green: the guard at 418 hides it, and only cycle_exit (137 instead of null) would differ. Asserting cycle_exit is None in test_at_the_cap_during_the_cycle covers that.",
      "suggested_name": "test_no_exec_of_any_kind_starts_after_the_cap",
      "target": "bench/harness_trial.py:418 and :563 (nothing starts once capped)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: every TheStop test stays green if _Watch.exec returns the interrupted exec's real result instead of the fixed 137. The fake always answers 137 itself (tests/bench_budget_support.py, BudgetEnv.answer). Plan rule 2 says no answer is recorded after the stop. A resolve that ends with exit 0 just after the cap would show the difference.",
      "suggested_name": "test_an_exec_that_succeeds_after_the_cap_is_still_a_failed_one",
      "target": "bench/harness_trial.py:423-428 (an exec that ends after the cap is a failed result)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: test_the_cycle_gets_its_timeout_and_124_is_out_of_time stays green if 124 only sets capped and runs no stop. The plan revision says 'Exit 124 starts the stop too', but the test never asserts env.stops(). One line fixes it: assertEqual(len(env.stops()), 1), with the closing reads after it.",
      "suggested_name": "test_the_cycle_gets_its_timeout_and_124_is_out_of_time (existing)",
      "target": "bench/harness_trial.py:569-571 (exit 124)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: test_a_hung_smoke_trial_has_its_own_limit stays green without timeout=SMOKE_TIMEOUT on the 'hidden' and 'harness' trials. Only the oracle hangs in the test. The nop trial shares the oracle's call at line 196, so it is covered.",
      "suggested_name": "test_every_hung_smoke_trial_has_the_smoke_limit",
      "target": "bench/smoke.py:203 and :219 (timeout=SMOKE_TIMEOUT)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: test_the_stop_command_ends_every_process_and_leaves_the_container_up stays green with range(1) instead of range(3). The plan's first risk is an exec that was just starting, and no test starts a process after the first round. A second docker exec made about 0.5 s into the stop would prove it.",
      "suggested_name": "test_a_process_started_during_the_stop_is_ended_too",
      "target": "bench/harness_trial.py:111 (the stop's three rounds)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive, two small guards: no test gives record.cost a negative cost (without 'value >= 0' it would lower the spend and let more trials start), and no test needs _ROUNDING (every boundary sum in the tests is exact in binary). For the second, use costs such as 0.1 and 0.2 with a trial cap of 0.1 and a run cap of 0.4.",
      "suggested_name": "test_a_negative_cost_counts_the_trial_cap / test_a_decimal_sum_equal_to_the_cap_fits",
      "target": "bench/record.py:251 and bench/budget.py:34"
    },
    {
      "blocking": false,
      "missing": "Slightly weaker than before: the trial's exception_type is now AgentTimeoutError, so this line no longer checks that the exception type is kept out of stdout. 'FakeError' now occurs only in the fake's traceback text. Add assertNotIn('AgentTimeoutError', out).",
      "suggested_name": "test_an_exception_counts_and_a_missing_result_drops_the_pair (existing)",
      "target": "tests/test_bench_ab_ac12.py:33 (assertNotIn('FakeError', out))"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_budget_support.py (BudgetEnv, budget_trial, cancelled_trial, go). Both blocking tests can be written with it, plus a delayed event for the cancellation and a slow setup exec. No change in bench/ is needed.",
      "requirement": "fixtures for the new tests",
      "status": "EXISTS"
    },
    {
      "notes": "Judged by reading the code and tests. I ran nothing and made no mutants, so each 'stays green' claim is from tracing the code. Gate results are as you reported them; in G0-flagged.txt I checked only that it lists AC-01 to AC-09 and run_exit 0.",
      "requirement": "basis of this review",
      "status": "EXISTS"
    },
    {
      "notes": "_Watch: first cap wins (ac06 during_the_stop), the stop is awaited before the closing reads (check_stopped), the watch and exec tasks are ended (no task left), the exec and the stop are bounded by STOP_WAIT, and a hanging cost read does not delay the time limit. _own_processes: the order, the format check, and the real Docker and Harbor tests. _ended: the completed exception and the kept counts. _error: each row, with capped and completed first. record.failure: the order, both timeouts and hostile values. record.cost: 0, the cap and the reported cost. record.capped and build: pass and completed false. ab._trial: both attempts' spend, the refused retry, both reasons and the unfinished flag (an equal one-task pair gives 'no difference', so a wrong flag shows). smoke._stop and _remove_new: AC-08.",
      "requirement": "deletion checks that hold (a named test would fail)",
      "status": "EXISTS"
    },
    {
      "notes": "test_bench_ab_ac05.py lost nothing. The timed-out trial test now checks both attempts' process groups and waits past the second escaped writer, the interrupt test sends a real SIGINT, and the cycle's environment is still checked exactly. test_bench_ab_ac12.py moved to the approved contract and still compares whole reports; the generic-exception case is now in test_bench_budget_ac03.py. The only loss is the exception-type assertion listed above.",
      "requirement": "changed WF-101 tests keep their coverage",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-102/cap-run/green/: exit 0, $0.529 at a $0.50 cap, and the second trial not started. The run was made at 6998492; per git log the one later commit, 18f63a5, is a test commit. The evidence folder has no jobs/ tree, so the AC-09 test can be repeated only with the original run folder.",
      "requirement": "AC-09 real run",
      "status": "EXISTS"
    },
    {
      "notes": "AGENTS.md and [gates] full set no numeric coverage floor. The new tests are in tests/, one file per AC, all tagged @ac(WF-102:AC-NN).",
      "requirement": "coverage floor, placement and markers",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-13T10:54:31+00:00 — tdd-reviewer <!-- agent-json:74b2377ff7 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "The new unpriced-model rule narrows this approved row. When the total cost is missing because one model has no price, the trial is now stopped once the priced part reaches the cap. The code and test_a_model_without_a_price_does_not_switch_the_cap_off agree, but the handoff's 'Plan revisions' section does not mention it. Add one line there so that the human sees the change at the merge. No test is missing.",
      "suggested_name": "",
      "target": "work/handoffs/harness/WF-102-bench-budget-caps.md:63 (AC-01 row 'unreadable or missing: nothing is stopped')"
    },
    {
      "blocking": false,
      "missing": "The test does not check that the late process started during the stop. The timer's result is dropped, so if that docker exec failed, or if the stop's first round began more than 0.6 s late on a slow host, the test would pass without proving the later rounds. Your range(1) mutant shows that it works on this host. Asserting that the late exec returned 0 would cover the first case.",
      "suggested_name": "test_the_stop_command_ends_every_process_and_leaves_the_container_up (existing)",
      "target": "tests/test_bench_budget_ac01.py:308 (the late 'sleep 504')"
    }
  ],
  "infrastructure": [
    {
      "notes": "I read the fixes diff, the changed code and the tests, and traced the mutants through them. I ran nothing; the mutant results are yours. Your message gives no gate results for 0686341, so G0 and G0b must be green at that head.",
      "requirement": "basis of this review",
      "status": "EXISTS"
    },
    {
      "notes": "(1) tests/test_bench_budget_ac06.py::test_while_the_watch_closes_the_closing_reads_still_run: the held cycle ends when the stop starts, and the cancellation comes 0.2 s into a 0.6 s stop, so it lands in close(). Without the close() in run's try, the closing reads and the last harness.json write are skipped and the check fails. (2) test_the_setup_counts_in_the_limit: a 2 s install step with a 3 s limit must leave less than 1.1 s between the cycle's start and the stop. A deadline counted after the setup gives about 3 s and fails.",
      "requirement": "the two blocking gaps of the previous round",
      "status": "EXISTS"
    },
    {
      "notes": "All are closed. STATUS and STORE are in check_stopped's markers, and cycle_exit must be null, which proves both guards. held_exit=0 on the resolve proves that a late success counts as a failed result. Exit 124 now requires one stop, with the closing copy after it. All four smoke trials hang and each is reported at 1 s. A process is started during the stop. The decimal sum really needs _ROUNDING (0.1 + 0.2 + 0.3 is over 0.6 in binary). The AgentTimeoutError assertion is in ab_ac12.",
      "requirement": "the non-blocking gaps of the previous round",
      "status": "EXISTS"
    },
    {
      "notes": "test_a_negative_cost_counts_the_trial_cap (tests/test_bench_budget_ac02.py) is sensitive to 'value >= 0' at bench/record.py:251. With the guard, costs -50, 8, 2 count 8 + 8 + 2 = 18, so 3 trials start and the report says $18.00. Without it the spend is -40, the 4th trial starts, and the call count and the report both fail.",
      "requirement": "the negative reported cost, checked by reading",
      "status": "EXISTS"
    },
    {
      "notes": "usage.spent_at_least: the mixed-model test fails if _cost goes back to summarize, because the cost is then null and the held cycle is never stopped. It also checks that the recorded cost stays null with its reason. 'except Exception': a RecursionError on the first read must be followed by a second read that stops the trial, so catching only TimeoutError fails. The shared _read loop keeps summarize's logic unchanged.",
      "requirement": "the production changes since the last review",
      "status": "EXISTS"
    },
    {
      "notes": "The green run was made at 6998492, before the change to _Watch._cost. For a session with only priced models, as in that run, spent_at_least returns the same sum as summarize, so I see no reason to pay for another run. The free test_a_capped_trial_is_still_verified_by_harbor goes through the new code with real Harbor and Docker; run it at 0686341 with BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1.",
      "requirement": "AC-09 real run",
      "status": "EXISTS"
    },
    {
      "notes": "No numeric floor is configured. The new tests are in the existing AC files under tests/ and carry their @ac(WF-102:AC-NN) tags.",
      "requirement": "coverage floor, placement and markers",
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
