# architecture

The `/architecture` skill: after the approved PRD and before tickets, design the system behavior first (sequences, state machines), let the author see, do and observe it in prototypes, then draw the C&C, module and allocation views and write ADRs in MADR, all in `docs/architecture/`.

## Derived from

- *Documenting Software Architectures: Views and Beyond*, chapters 1-10 (notes in `research/dsa-views-and-package.md` and `research/dsa-architecture-step.md`): a view per viewtype (C&C, module, allocation), each with a primary presentation and key, element catalog, context, behavior and rationale; behavior traced from use cases to sequences to state machines over the envisioned elements, then checked against structure; a mapping between views and to requirements; descriptive completeness in every key. Changed: views are chosen in advance for coding agents and one reviewer; the variability guide and per-stakeholder packets are dropped.
- `/system-sketch`: rounds, the frontier, G numbering, recommended answers, the HTML board through `lavish-axi`, research with trade-off tables, the cross-check board. Changed: the board takes sequence, state and ER diagrams, its lists are Upstream changes and Open, and research findings are `F` ids, because `R` already names the sketch's runtime parts.
- `prd-elicitation` (this repo's copy): input checks and explicit approval. Changed: it starts from the approved PRD and collects its Open for architecture.
- mattpocock `prototype`: copied and adapted into `prototype.md` and `assets/prototype-template.html`. Changed: one page per user flow runs the approved state machine (sees, does, observes), walkthrough tabs replay the sequences and flag mismatches, the author picks variants, and verdicts go to `prototypes.md` with Given/When/Then walkthroughs; no code is folded into the product.
- mattpocock `wayfinder`: ideas only (it cannot be loaded). Kept: the destination line, the README as index (Decisions so far, Not yet specified, Out of scope), typing open items by how they resolve, a light package when there is no fog. Dropped: tracker tickets, one decision per session, agent-chosen decisions.
- mattpocock `codebase-design`: loaded at run time for the module view (deep modules, seams, adapters, dependency categories, Design It Twice). Changed: component and connector stay the C&C view's words; "test surface" (its phrase "the interface is the test surface") names what the harness calls a `Seam:`, and "seam" keeps its meaning.
- mattpocock `domain-modeling`: loaded at run time for the glossary. Changed: ADRs use this skill's MADR template and are drafted in `docs/architecture/adr-proposed/`.
- The workflow harness (notes in `research/architecture-step-workflow-fit.md`): the uses table is the architecture reviewer's dependency map, each module gives the test surface (the harness's `Seam:` line) and path globs `/ticket-normalize` needs, the allocation view proposes `[areas.*]` and `[runtime]`, and ADRs are drafted outside `docs/adr/` because the guard blocks writes there.

## Files

- `SKILL.md` - the steps, the review loop, research, decisions and ADRs, glossary.
- `views.md` - what each item holds, how to draw it, what to ask, when it is done.
- `prototype.md` - the prototype procedure.
- `assets/board-template.html`, `assets/mermaid.min.js` - the review board (adapted from `/system-sketch`).
- `assets/prototype-template.html` - the sees, does, observes page; filled from one JSON block.
- `assets/readme-template.md`, `view-template.md`, `behavior-template.md`, `module-template.md`, `adr-template.md` - the output files.

## Not tested

- No run yet, no evals, no example.
- The board's whiteboard editing was built for flowcharts; sequence, state and ER diagrams may only take comments.
- Approved files are written by hand from the templates; `/system-sketch` uses a script for this.

## Next

- Run it on the ledgerlint example (`system-sketch/examples/ledgerlint/`) after a PRD exists for it, then build evals with `/skill-eval`.
- A copy of `ticket-generator` that reads `docs/architecture/`: require an approved README, cut slices from SEQ paths, take `area` from the work assignment table, add a `## Architecture` section with MOD, IF, ST, PT and ADR ids, and draft each AC's `Seam:` line from the module's test surface and its allowed fakes from the module's seams.
- The rest of the loop: `/ticket-normalize` derives `allowed_paths` from module globs and passes `views/modules.md` as the dependency map; `/gate` does the same; protect `docs/architecture/` during ticket runs (for example in `extra_harness_paths`).
- Reviewer glossary checks in the build step, to be discussed.
- The workflow harness uses "seam" for the interface a test calls (`ticket-normalize.md:24`, `ac-red.md:23`, `tdd-reviewer.md:46`), which is not Feathers' meaning; consider renaming it there to "test surface".
