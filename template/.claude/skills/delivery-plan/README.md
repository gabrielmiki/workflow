# delivery-plan

The `/delivery-plan` skill: after the approved architecture and before `ticket-generator`, plan the build as milestones that each end in a runnable demo, cut the current milestone into vertical slices grouped into one-week iterations, and propose the branching and CI setup, all in `docs/plan/`.

## Derived from

- mattpocock `wayfinder`: ideas only (it cannot be loaded). Kept: a destination, the README as index (Decisions so far, Not yet specified, Out of scope), fog of war (only the next two milestones charted), refer by name, HITL and AFK, the frontier. Dropped: decision tickets, the issue tracker as the map, one ticket per session.
- mattpocock `to-tickets`: ideas only (it cannot be loaded). Kept: tracer-bullet vertical slices, prefactoring first, expand-contract, blocking edges, quizzing the author on granularity and edges, the frontier. Changed: slices stay rows in a plan; `ticket-generator` writes the ticket files. Dropped: integration branches, which clash with the harness's no-stacking rule.
- `/architecture`: the input checks, the G round format, explicit approval, the README as index, and the hand-off. The slices come from its SEQ, ST and PT ids, the footprint from its allocation view, and the order from its module uses table.
- Industry practice (notes in `research/delivery-planning-and-branching.md`): walking skeleton first, story mapping, iterations and increments, Shape Up's appetite (fixed time, variable scope), trunk-based development with short-lived branches, a fast per-PR CI stage with the slow suite on the default branch.
- A past project's run data (notes in `research/mezzo-rhythm.md` and `research/mezzo-workflow-problems.md`): the defaults in `calibration.md`, the run kit in M1, "author looks" as a proof, the follow-up reserve and parking list, acceptance criteria approved per milestone.
- The workflow harness (notes in `research/ticket-planning-workflow-fit.md`): the plan lives outside the ticket folder, milestones ride in labels and body sections that `h ticket validate` accepts, and `[runtime]` and `[areas.*]` go in a harness PR before M1.

## Files

- `SKILL.md` - the steps and the milestone review.
- `calibration.md` - the defaults and how to measure them from the signals log and merged PRs.
- `assets/readme-template.md`, `assets/milestone-template.md` - the output files.

## Tested

- Eval suite in `evals/`: 12 cases on the shelfmark practice project, a fake `gh` for PR and CI history. Run 1 gain +0.38; grader agreed with the author on 16 of 16; break test caught 10 of 10. Details in `evals/README.md`.
- Not tested on a real project yet.

## Next

- Run it on a real project with an approved architecture.
- The `ticket-generator` copy is in `ticket-generator/`; untested.
- Workflow PRs the plan proposes but cannot make: harness signals in the slice PR or once per iteration; G2 runs the fast checks, and the full gate moves to a nightly job on the default branch and to milestone exit (a ready PR waited about 50 minutes in the merge queue, so three dependent PRs delayed the next slice by about 2.5 hours); follow-ups written to the milestone's Parking list instead of new tickets; acceptance criteria approved per milestone; a `frontier` command; a dependency cycle check.
