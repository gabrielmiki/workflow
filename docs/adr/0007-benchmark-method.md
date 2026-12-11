# ADR-0007: Harness versions are compared by a paired, hands-off benchmark

Status: accepted, 2026-12-11. Implements #91; method from docs/evaluation.md (#89, section 4).
Amended 2026-12-11: a run's relevant data is committed (was: results stay out of git).

## Context
A harness change is a change to how agents work, and its effect shows only across many tickets.
Pilot use measures it, but slowly: weeks per version, with the project's own work as the noise.
A change of class *change* (a new step, command or gate) needs a faster answer before it merges,
and the answer has to be honest about what a small suite can detect: a harness swap flips about
as many task outcomes as a rerun of the same harness (arXiv:2610.04433).

## Decision
**Two harness versions are compared on fixed ticket-level tasks, paired and interleaved, by a
benchmark that runs from refs to report with no person in the loop. It reports a verdict per
measure against a noise floor, and it is trusted only after it separates a known-bad version.**

- **Runner: Harbor.** Tasks in its layout (instruction, environment, reference solution, hidden
  tests). Our own agent runs the real harness: install at a ref with the unmodified installer,
  then `h cycle`, with the guard on. Harbor's built-in agent skips hooks, so it is not used.
- **The harness under test is never modified for the benchmark.** What a hands-off run needs
  and the harness does not have lives in the benchmark: a simulated human (scripted answers, a
  persona model for the rest, at most 3 per trial) and a fake cross-family reviewer. Review
  quality is measured by `h review canary` instead.
- **Paired design:** the same model, tasks and limits for both versions; A and B interleaved;
  3 repeats per task at the full level.
- **Verdicts from continuous measures, not the pass rate alone.** Per measure: the paired
  per-task difference with a bootstrap confidence interval, against the A-vs-A noise floor
  cached per base ref. *Better* or *worse* only when the interval excludes zero and goes beyond
  the floor; *no difference* inside ± the floor; *inconclusive* otherwise. The pass rate guards
  against large regressions.
- **Fingerprints:** every result carries the model, the harness tree hash, the task hash, the
  Harbor version and the machine label; results with different fingerprints are never compared.
- **Validation before trust:** a known-bad variant (first: v1.0 with the scope guard off) must
  come out *worse* than its base before any report says "validated".
- **Advisory only:** the benchmark reports; the owner merges.
- **Relevant data is committed:** per run, the report, the trial records, the noise-floor entry
  and a manifest, through their own PR, after a scan for credentials and personal paths.
  Transcripts and logs stay local. A machine label is part of the fingerprint, so noise floors
  are per machine.
- **Levels:** smoke (no model, in CI on every harness PR), quick (1–2 tasks, 1 repeat), full
  (every task, 3 repeats; per PR of class *change*, and once per tag).

## Consequences
- A *change* PR waits for a full run, hours and up to $200 (caps tuned in #92).
- With 5 tasks, small pass-rate effects stay *inconclusive*; cost, tokens, minutes and the signal
  measures carry the sensitivity.
- The simulated human is an approximation of the owner: questions it answers are counted, so a
  change that adds questions shows up even when the answers are easy.
- Changes that act before tickets exist (planning steps such as VISION.md) are not measured by
  this benchmark; they need a project-level driver, decided with them.

## Alternatives considered
- **Pilot measurement only:** too slow to judge a change before merge; it stays as the second
  source (docs/evaluation.md).
- **Pass rate as the verdict:** too coarse for a small suite.
- **Harbor's built-in agent and simulated user:** skip the hooks, and the simulated user works
  only with built-in agents.
- **A runner of our own:** would rebuild containers, hidden-test verifiers and repeats.
- **Committing everything:** too large, and in a public repo transcripts expose home paths and
  task solutions.
- **Committing nothing:** runs from two machines could not be pooled or audited.
- **Public benchmarks only (SWE-bench Pro, Terminal-Bench):** they measure the model on issues,
  not the harness's loop of spec, scope, gates and questions; selected tasks may join later.
