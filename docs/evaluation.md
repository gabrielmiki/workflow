# Evaluating the harness

How a harness version is measured, where problems are written down, and what a change to the
harness needs before it merges. Decided in #89; the benchmark is #91.

## 1. A version to measure against

`v1.0` is the version the first pilots install. Harness changes still merge into `main`, but
pilots move only together: a batch of changes, a new tag, then `install.py --upgrade` in each
pilot. Each pilot's friction log notes the version it runs and the date it was installed or
upgraded, so a version's measurements are the signals between two upgrade dates.

Each tag gets a version note, `docs/versions/vX.Y.md`: one row per change (change, issue, class,
measure it should move, verdict, evidence) and the benchmark's summary table. A verdict is
`helped`, `hurt`, `no effect` or `confounded` (the evidence cannot separate this change's effect
from others'). A run's relevant data (report, trial records, noise floor, manifest) is
committed through its own PR; transcripts and logs are not (ADR-0007).

Versions: **patch** for corrections only, **minor** when the batch holds a change, **major** for a
structural change with its ADR.

## 2. The measures

Most are already in the signal store. `h signal summary --since YYYY-MM-DD` counts them and lists
the record ids behind each count. For every measure, lower is better.

| Measure | Source |
|---|---|
| Gate failures after the agent believed it was done | `gate_failure` |
| GREEN attempts per AC | `ac_iteration` |
| Scope blocks: amended (scope too narrow) vs not amended (agent drifted) | `scope_block` + `resolution` |
| Guard refusals of Tier A/B paths | `scope_block` (its `reason`) |
| Review findings and how each was disposed | `review_verdict`, `review_disposition` |
| Tests green, app wrong | `test_escape` |
| Questions to the human, and minutes waiting | `human_pause` |
| Minutes per phase | `phase` |
| Context pressure: compactions, tokens at each phase | `compaction`, `context_size` |
| Aborted runs, status overrides | `abort`, `status_override` |
| Cost of a ticket (money or usage) | by hand: the friction log, at close (`/cost`) |
| Defects found after merge | by hand: an `escaped-defect` label on the pilot's issue, linked to the ticket |
| The harness got in the way wrongly (a wrong refusal, a step that added nothing) | by hand: a friction log entry; only a person can judge it |

Nothing is added to `template/` for this. If adding these up by hand proves tedious, a small
reader goes in `tools/`.

## 3. The friction log

Each pilot keeps `work/friction.md`, committed with its work, copied from
[examples/friction.md](../examples/friction.md). It opens with the harness version and the date it
was installed or upgraded, then one row per problem:

| Date | Ticket | Step | What happened | Cost | Severity |
|---|---|---|---|---|---|
| 2026-12-NN | T-3 | /ac-green | guard refused data/review/ch03.md, an output the step needed | 10 min | blocks |

- Severity: `blocks` (could not go on without bypassing the harness), `slows` (worked, at a cost),
  `noise` (no cost, just wrong or confusing).
- A ticket's cost (`/cost` at close) is a row with Step `close` and Severity `-`.
- The log records what happened. It proposes no fixes: those come in the batch.
- `work/` is not Tier B, so the agent can write the log as well as the human. The first pilot
  checks whether that is right.

## 4. Two classes of change

A full benchmark run is too large for every PR, so a harness change is one of two classes:

| Class | What it is | Before merge | Full benchmark run |
|---|---|---|---|
| **correction** | restores intended behaviour; cites a defect or friction entry; adds no step, command, gate, record type or tier | regression test, `h selftest`, `module_view --check`, benchmark smoke | not per PR: covered by the batch run before the tag |
| **change** | new or changed behaviour: a step, command or gate, or prompt text that steers the loop | the above, plus a full A/B (PR label `bench`), plus an ablation (the step off) when it adds a step | per PR |

- Every tag gets one full A/B of the whole batch against the last tag: corrections can interact.
- A correction for a `blocks` friction entry may ship alone as a patch tag with the smoke level
  and one quick task; the next batch run covers it.

Until the benchmark (#91) exists, the benchmark steps are skipped and the PR says so.

## 5. Rules for changing the harness

A change to `template/`, `install.py` or `tools/` must:

- cite a friction log entry, a measure from section 2, or a defect, in its issue;
- come with an ADR when it changes the structure (a new group, layer, verb, record type or tier);
- pass `python3 tools/module_view.py --check` and the tests;
- state in its PR its class, which measure it should move, and in which direction.

[.github/pull_request_template.md](../.github/pull_request_template.md) carries these lines.
