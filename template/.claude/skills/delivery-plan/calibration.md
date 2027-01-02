# Calibration

The Cadence table holds the numbers the plan is cut with.
Measure them from the project's own history when there is enough of it; otherwise use the defaults, and say so in the table's Source column.

## Defaults

Measured on a past project built with this workflow: four steady weeks, three parallel sessions, one author.

| Parameter | Default | Why |
|---|---|---|
| Iteration length | 1 week | weekly throughput was stable; daily throughput was noise |
| Slices per iteration | 8-10 per parallel session, at most 24 with 3 sessions | 29 a week was the median with 3 sessions, 8-11 with 1; plan below the median |
| Follow-up reserve | 30% of each iteration | each finished ticket raised 1.45 follow-ups, and the backlog grew every week without a reserve |
| Parallel sessions | 3, or 2 when the author is part-time | no gain past 3; each ticket took twice as long with 3 open as with 1 |
| Size bands | S under 500 lines, M 500-1,500, L 1,500-3,000, split above 3,000 | lines changed in the feature PR, tests included; S and M finished in about 2.5 h, L in about 4 h, above 3,000 in about 9 h |
| Milestone appetite | 1-2 iterations | short enough that the demo arrives while the feedback still matters |
| Author questions | about 4 per slice | approve ACs, approve proofs, one technical question, merge |

Size bands map to the ticket's `complexity` field: S is `simple`, M is `medium`, L is `complex`.

## Measuring

Measure when the project has at least two weeks of merged tickets under its current setup.
Use the harness signals log (`work/signals/signals.jsonl`, or the path in `.harness/config.toml`) and the merged PRs (`gh pr list --state merged --json number,title,mergedAt,createdAt,additions,deletions,headRefName,autoMergeRequest`, and `gh run list` for `merge_group` runs).
Skip weeks when the setup changed (new gates, new parallelism), and take the median of the last four steady weeks, or of every steady week when there are fewer.

| Parameter | How |
|---|---|
| Slices per iteration | merged feature PRs that name a ticket, per week, divided by the parallel sessions used that week |
| Follow-up reserve | the share of merged tickets that were follow-ups raised by other tickets, rounded to 10%; also report `follow_up` events per merged ticket, because above 1 the backlog grows |
| Parallel sessions | most distinct `checkout` values writing in the same hour; compare hours per ticket at each level |
| Size bands | feature PR additions plus deletions against hours from the ticket's first signal to its merge; put the split line where the median passes one working session |
| Author questions | `human_pause` events per merged ticket, and the median wait on each kind |
| PR wait to merge | median time from joining the merge queue (`autoMergeRequest.enabledAt`, or the start of the PR's `merge_group` workflow run) to `mergedAt`; open-to-merge also counts CI and review, so report it only as an upper bound; measure it from every merged PR, tickets or not, even before the first ticket |

Write a script for the measurement in the scratch folder, never in the target repo, and state each number with the weeks it came from.
A measured value replaces its default only when it rests on at least ten merged tickets.
