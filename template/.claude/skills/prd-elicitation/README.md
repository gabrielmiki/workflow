# prd-elicitation

The `prd-elicitation` skill: interview the author from the approved VISION.md and `docs/sketch/`, then write a PRD in `docs/prd/` with an FR/NFR register.

## Derived from

- `workflow/template/.claude/skills/prd-elicitation` (the original stays unchanged there): kept ask-before-generate, rounds and the frontier, the categories, the FR/NFR register, sensitive-area drilling, and the compliance labels for `ticket-generator`.
  Changed: Phase 0 reads the vision, the sketch and the glossary and stops on unapplied vision changes; round 1 starts from the sketch's Open for the PRD; every requirement has a Source and every UC and QS is covered; the PRD goes to `docs/prd/` from `assets/prd-template.md`; an approval phase and a revise mode (`revise.md`); the skill is user-invoked; the handoff goes to the architecture step.
  Dropped: "Testing decisions" (seams and prior art move to the architecture step).
- `/project-vision` and `/system-sketch`: the round format (G numbers, at most 6 counted, ➡️ recommendations, reopened numbering), facts versus decisions with examples, research with an explicit go, Vision changes, explicit approval.
- mattpocock `domain-modeling`: loaded at run time with the Skill tool. Changed: challenges become G questions; no ADRs.

## Files

- `SKILL.md` - the phases.
- `revise.md` - revise mode, read when the author chooses revise.
- `assets/prd-template.md` - the PRD's shape.

## Next

- Evals (the author runs them elsewhere).
- The architecture skill, which reads `docs/prd/` and `docs/sketch/` and writes `docs/architecture/` and `docs/adr/`.
