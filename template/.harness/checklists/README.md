# checklists/ — project lessons, kept out of the process files

Commands describe the **process**, which is the same in every project. Lessons learned from specific
incidents go **here**. If they were pasted into commands, the commands would grow with every retro and stop
being portable.

| File | Read by | Fed by |
|---|---|---|
| `scope-sweep.md` | `/ticket-normalize`, before allowed_paths is approved | `/harness-retro` |
| `elicitation.md` | the `prd-elicitation` skill, in its interview | `/harness-retro` |
| `review-focus.md` | every reviewer agent + the cross-family reviewer prompt | ADRs, retros |

Each item has an id (`S-01`). The spec step records a result per id (`hit → file (reason)` or `no hit`),
and `tdd-reviewer` checks that every id has one. A retro adds a line **here**. It edits a command only
when the process itself changes.
