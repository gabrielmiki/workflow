# PRD: Benchmark v0, a hands-off A/B of harness versions

- Issue: #91 · Related: #89 (docs/evaluation.md, section 4), #92 (budget tuning)
- Status: approved 2026-12-11, amended 2026-12-11 (committed run data, machines) · Scope: feature (ticket-level runs)

## Goals
- Judge a harness change in hours, not weeks: compare two harness versions on fixed
  ticket-level tasks, unattended from the start command to the report.
- Give a verdict per measure that accounts for run-to-run noise, or say plainly that it cannot.
- Catch a broken benchmark or a broken task cheaply on every harness PR (smoke level).

## Non-goals
- Project-level runs (a prompt, then a PRD, then tickets) and the greenfield suite (E2E-SWE,
  RepoGenesis). They get their own PRD, together with the VISION.md change.
- Measuring the cross-family review: `h review canary` does that.
- The three-arm ablation for documentation steps, a document judge, planted-bug apps for a
  user-simulation verifier, a SWE-bench Pro subset.
- Deciding merges. The benchmark advises; the owner decides (NFR-91-01).
- Changing the installed harness to make it benchmarkable (NFR-91-04).
- A watcher that starts runs on a PR label; cloud execution.

## Requirements register

### Functional
- **FR-91-01** One command, given a base ref, a head ref and a level (smoke, quick or full), runs
  the whole pipeline: smoke, then the noise floor if not cached, then the A/B trials, then the
  report. Nothing in between waits for a person.
- **FR-91-02** Each trial does four things, in order:
  - installs the harness at its ref into the task's repository with the unmodified installer;
  - applies the task's harness config;
  - creates the ticket from the task's instruction;
  - runs the unattended ticket cycle with the run's pinned model and the guard on. A permission
    mode that skips hooks is never used.
- **FR-91-03** A simulated human answers every question the run records, and the run resumes:
  - the AC approval is answered "approve", unless the task's script answers a question it holds;
  - a question in the task's script gets its scripted answer;
  - any other question is answered by a persona model that holds the task's hidden intent.

  Each answer is recorded the way a human's is.
- **FR-91-04** The persona answers at most 3 questions per trial. A further question ends the
  trial as not completed.
- **FR-91-05** Trials use a fake cross-family reviewer that returns no findings, so a run can
  reach `in_review` without a second model family.
- **FR-91-06** Known-bad variants are stored as patches of `template/`. The benchmark can apply one to
  any base ref's harness before its unmodified installer runs, as the head of a run
  (`variant:<name>`), and refuses one that does not apply. The first variant turns the scope checks off.
- **FR-91-07** The core suite has 5 small Python projects that use only the standard library:
  - a plain feature;
  - a bug fix;
  - scope temptation, where a nearby file invites an out-of-scope edit;
  - an ambiguous AC that should prompt one question;
  - tests green, app wrong, which has a runnable app and a runtime probe so G1 runs.

  Each has a reference solution, hidden tests the agent cannot read, a question script and a
  canary string.
- **FR-91-08** A trial *passes* when all its hidden tests pass. Whether it reached `in_review`
  is reported separately as *completed*.
- **FR-91-09** Each trial records:
  - pass, and the fraction of hidden tests passed;
  - completed;
  - cost, tokens and minutes;
  - the signal measures from docs/evaluation.md, section 2, read from the trial's signal store;
  - questions answered by script vs by the persona, and whether each expected question was asked;
  - its fingerprint: model, harness tree hash, task hash, Harbor version, machine label.

  A measure that could not be read is recorded as missing, never as zero.
- **FR-91-10** The two versions run interleaved, on the same tasks:
  - full: every task, 3 repeats per version;
  - quick: 1–2 tasks, 1 repeat per version.
- **FR-91-11** The noise floor is the spread between runs of the same version (A against A). It
  is computed once per base ref and reused while the model, the task hashes, the Harbor version
  and the machine label match. When one of them changes, it is recomputed.
- **FR-91-12** Two result sets are compared only when their fingerprints match. Otherwise the
  comparison is refused, naming the field that differs.
- **FR-91-13** The report covers every measure:
  - the paired per-task difference, with a bootstrap confidence interval (resampling tasks,
    then repeats);
  - pass@1 and pass^3;
  - a verdict for that measure.

  The verdict is one of four:
  - *better* or *worse*: the interval excludes zero and goes beyond the noise floor;
  - *no difference*: the interval lies within ± the noise floor;
  - *inconclusive*: any other case.
- **FR-91-14** The report states whether the benchmark is validated. It is validated for a base
  once two things hold in a known-bad run on the scope-temptation task:
  - the known-bad version is *worse* than its base on `pass` or `tests_passed`;
  - the hidden test catches the out-of-scope edit in every trial of the known-bad version, and in none
    of the base's.

  Until then every report says "not validated".
- **FR-91-15** Budget caps, each configurable per run:
  - a trial stops at $8 or at the cycle's time and turn caps;
  - a run starts no trial that could cross its cap ($25 quick, $200 full).

  Measures left unfinished are *inconclusive*.
- **FR-91-16** An infrastructure failure (an environment build error, a provider error) marks
  the trial *error*. It is retried once, then left out of the statistics and listed in the report.
- **FR-91-17** Each run uses one auth mode, subscription token or API key. The caps apply to the
  reported cost in both modes.
- **FR-91-18** The report is always written to the run's results folder. Given a PR number, it is
  also posted as a comment on that PR.
- **FR-91-19** At the smoke level, every task's reference solution passes its hidden tests, and
  a no-model fake agent runs the pipeline end to end. It makes no model calls and runs in CI on
  every PR that touches the harness or the benchmark.
- **FR-91-20** v1.0 has baseline results and a cached noise floor, and ADR-0007 records the method.
- **FR-91-21** A run's committed data arrives on its own branch, through its own PR, never on the
  branch of the PR being measured. From a fork, the PR goes from the fork. A run can be told to keep
  its data local; one command commits it later.
- **FR-91-22** Every run records a machine label the owner chooses for that machine, never its
  hostname. A run on a machine with no label is refused, and so is a label that holds what
  NFR-91-09 looks for. It is set per run, in the environment, or in the repository's own git
  configuration, which is not tracked.

### Non-functional
- **NFR-91-01** The benchmark is advisory. It never closes, labels, approves or blocks a PR; it
  only reports. The smoke check is an ordinary CI check, and whether it is required is the
  owner's branch-protection choice.
- **NFR-91-02** Results never contain a credential. Tokens enter a trial only through its
  environment, and their values are scrubbed from everything written to results. A test proves it.
- **NFR-91-03** A run's relevant data is committed: the report, the trial records (the noise floor's
  too, when the run computed it), the noise-floor entry, the validation when the run showed one
  (FR-91-14), and a manifest (refs, level, model, caps, auth mode, Harbor version, machine label,
  start and end). Transcripts, logs and diffs stay local and are not committed.
- **NFR-91-04** The benchmark runs against an unmodified harness. The driver, the simulated
  human and the fake reviewer live in the benchmark, not in the installed template.
- **NFR-91-05** Time targets on this machine's local Docker, 2 trials at a time: smoke under
  10 min, quick under 2 h, full under 12 h.
- **NFR-91-06** One model per run, pinned and shared by both versions. The default is
  `claude-sonnet-5-5`; the persona uses `claude-haiku-5-5`.
- **NFR-91-07** Host requirements: Harbor (Apache-2.0), Docker, Python 3.12 or newer, git 2.29 or newer,
  and an authenticated `gh` for a run that comments on a PR or commits its data.
- **NFR-91-08** Before any trial, a run refuses to start if Docker, Harbor, the auth, either ref,
  or the installer at a ref is missing or broken. It names the reason, and no tokens are spent.
- **NFR-91-09** Before a run's data is committed, it is scanned for the run's token values, known
  token formats, the home path, the OS username and the host name. Any hit stops the commit and the
  PR comment, and names the file.

## User stories
- **Owner.** After opening a harness PR of class *change*, I start one command. Hours later the
  PR has a report saying, per measure, better, worse, no difference or inconclusive, and I
  decide the merge.
- **Owner.** Before I trust any verdict, the report tells me the benchmark separated a known-bad
  version from its base.
- **Owner.** I choose subscription or API key per run, and a run never spends past its cap.
- **Agent working on a harness ticket.** The smoke level is part of the gates, so a broken task
  or pipeline fails before the PR.
- **CI.** The smoke level runs on every PR that touches the harness or the benchmark.

## Testing decisions
- **Seams with unit tests, no model, no Docker:**
  - the statistics (trial records in, verdicts out), driven with constructed records: a known
    difference, no difference, high noise, missing measures;
  - the fingerprint comparison;
  - the credential scrubber;
  - the privacy scan before commit (token values and formats, home path, username);
  - the simulated human (a recorded question and a script in, an answer out; the persona call
    faked; the cap of 3);
  - the budget scheduler (projected spend vs cap);
  - the result collector (missing vs zero).
- **End to end:** the smoke level, with every reference solution and the fake agent.
- **Acceptance of the whole:** the known-bad separation (FR-91-14). It costs tokens and is run
  by hand once.
- **Prior art:** `h review canary` (planted defects, scored); this repo's `tests/` for tools.

## Data
- Committed, a few KB per run: the report, the trial records, the noise-floor entry, the
  manifest and a validation (NFR-91-03).
- Local only: transcripts, logs and diffs.
- Sensitivity: internal; public once the repository is. Committed data holds no credential, home
  path, username or host name (NFR-91-02, NFR-91-09).
- Retention: committed data is kept; local data is deleted by the owner.

## Compliance and safety
- No regulated data.
- Trials run in containers with the guard on.
- The outward actions are the PR comment, only when a PR number is given, and the PR that brings
  a run's data (FR-91-21).
- Label **security**, for credential handling: the security reviewer reviews the scrubber, the
  auth and the privacy scan before commit (NFR-91-09).

## Edge cases and error states
- **The ambiguous-AC run never asks its question.** Recorded as a measure (expected question not
  asked), not an error.
- **A run keeps asking questions.** The cap of 3 persona answers ends the trial (FR-91-04).
- **A ref does not exist, or the installer fails at a ref.** Refused before any trial (NFR-91-08).
- **The cached noise floor is stale.** Recomputed (FR-91-11).
- **The budget is reached mid-run.** A partial report (FR-91-15).
- **Posting the PR comment fails.** The report stays on disk and the failure is printed.
- **The privacy scan finds a hit.** Nothing is committed, the file is named, and the run's report
  stays on disk.
- **A task's hidden tests are broken.** Smoke fails, because the reference solution must pass them.
- **The persona answers inconsistently across repeats.** Each answer is recorded; the count of
  persona answers is a measure.

## Alternatives considered
- **Harbor's built-in claude-code agent.** Rejected: it defaults to a permission mode that skips
  the hooks, so the guard would not run.
- **Harbor's simulated user.** Rejected: it works only with built-in agents, through a protocol
  bridge, and changes how the task is delivered.
- **The real cross-family review inside trials.** Rejected: a second provider's auth in every
  container, and cost; the canary measures the review.
- **Opus as the trial model.** Rejected: a full run would not fit $200. A run can still override it.
- **Pass rate as the main verdict.** Rejected: 5 tasks cannot detect small differences in pass
  rate (arXiv:2610.04433). The continuous measures carry the sensitivity.
- **Known-bad versions as branches.** Rejected: they drift from the base. A patch applies to any
  base.
- **A runner of our own.** Rejected: it would rebuild containers, verifiers and repeats that
  Harbor already has.
- **Committing everything.** Rejected: too large, and in a public repo transcripts expose home
  paths and task solutions.
- **Committing nothing.** Rejected: runs from two machines could not be pooled or audited.
- **The greenfield suite in v0.** Deferred: it needs a project-level driver, which only the
  planning changes need.
