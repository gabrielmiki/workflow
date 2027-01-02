# project-vision

The `/project-vision` skill: grill the author, research what their answers depend on, draft a VISION.md, and stress-test it with hypotheticals.

## Derived from

- `vision_skill_reference/` (the `/vision` skill): kept the vision anatomy, the aligns/resisted decision rule, and the fault-line hypotheticals with both sides argued. Dropped PR-history mining, STRATEGY.md section mode, and the lavish-axi HTML review board; hypotheticals run in the terminal instead.
- mattpocock `grilling`: kept the design tree, frontier rounds, recommended answers, and the facts-versus-decisions split. Changed: the tree is rooted in the vision sections, and world facts go to research stages.
- `research/vision-md-content.md`: the section list (users and problem, success, constraints, open questions) and the agent-oriented changes (stable IDs, feature scope).
- mattpocock `domain-modeling`: loaded at run time with the Skill tool, not copied. Changed: its challenges become G questions, and it offers no ADRs (they start at architecture, after the PRD).

Added: research stages in `docs/research/vision/stage_<n>.md`, feature scope with parent visions, revise mode (`revise.md`), and work-content scrubbing.

## Evals

`evals/` holds the test suite: cases in `evals/cases/`, run results in `evals/results/`, and a run log in `evals/README.md` that says how to run it and what each change did to the scores.
