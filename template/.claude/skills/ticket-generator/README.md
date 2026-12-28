# ticket-generator

A copy of the workflow repo's `ticket-generator` skill, changed to write the tickets of the current milestone in `docs/plan/`, one per slice, with the design in `docs/architecture/`.
The original in `workflow/template/.claude/skills/ticket-generator/` stays unchanged.

## Derived from

- The workflow `ticket-generator`: kept the TOML front-matter, the Gherkin AC rules, ASSUMPTION lines, prose scope with `allowed_paths` left to `/ticket-normalize`, `h ticket validate`, and the handoff to `/ticket-load` and `/ticket-normalize`.
- `/delivery-plan`: the slices, their order, size bands, blockers, area, HITL or AFK, and proof now come from the milestone file. Phase 1's own slicing became a check that reports problems back to the plan; the "about 200 lines" limit became the plan's size bands.
- `/architecture` (its README's Next): the gate on an approved README, the `## Architecture` section with MOD, IF, SEQ, ST, PT and ADR ids, and the draft `Seam:` lines from each module's test surface and allowed fakes from its seams.
- mattpocock `to-tickets`: ideas only. Kept: acceptance criteria that fail on today's code (and the three kinds that don't), a demo line per ticket, tickets readable by a fresh session, no file paths or code except a prototype's decision snippet, the tracker's own blocking links, a check for slices too small to split, the "it's working if" list as Step 5. Dropped: the integration branch for expand-contract batches that cannot stay green, which clashes with the harness's no-stacking rule; such a batch goes back to the plan.

## What changed from the original

- Gate: also requires an approved `docs/architecture/README.md`, an approved `docs/plan/README.md`, and a current milestone with slices.
- Scope: only the current milestone's slices, one ticket each, in plan order; no ticket for later milestones.
- Fields: the title carries the slice name and id; `area`, `traces_to`, `dependencies` and the `hitl`/`afk` label come from the slice row; `complexity` from the size band; a `milestone:M<n>` label.
- New sections: `## Milestone` (destination, demo line, demo step) and `## Architecture`.
- ACs come from the cited SEQ flows, ST transitions, PT walkthroughs and the demo step; "author looks" slices get an AC naming what the author sees.
- Harness paths (`.harness/`, workflows, the README's For the harness lines) stay out of tickets, for the harness PR.
- Handoff: slice-to-ticket list, harness PR first, milestone ACs approved as one batch, start from the Frontier, follow-ups to the Parking list.
- The plan, design and PRD are never edited; the slice-to-ticket map goes in the chat, not in the milestone file.

## Tested

- Eval suite in `evals/`: 7 cases on the shelfmark practice project, the real `h ticket validate`, and a fake `gh`. Run 1 gain +0.29; after fixes every case scores 1.00 with the skill; grader agreed with the author on 16 of 16; break test caught 10 of 10. Details in `evals/README.md`.
- Not tested on a real project yet.

## Known gaps

- A vertical slice through the desk screen, lending and records spans two harness areas, while a ticket has one `area`; runs record it as an assumption. It belongs to `/delivery-plan` or the harness.
- Batch AC approval at `/ticket-normalize` needs a workflow change; today it approves one ticket at a time.
- Allowed fakes sit in the `## Architecture` section, not per AC, until `/ticket-normalize` reads them.

## Next

- Run it on a real project after `/delivery-plan`.
