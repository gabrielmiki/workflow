# harness-setup

The `/harness-setup` skill: run once after `install.py` has put the workflow harness in a repo. It detects the repo's facts, asks the author only what it cannot detect, fills `.harness/config.toml`, the checklists, `AGENTS.md` (WHAT, WHY, HOW, pointer map), `CLAUDE.md` and `README.md`, and verifies with `h config`, `h render`, `h selftest`, `h preflight` and `h ticket validate`.

## Derived from

- The workflow repo's installer next steps (`workflow/README.md`, "Install"): the four manual steps become one guided run. Nothing in the harness changed.
- The `/project-vision` and `/delivery-plan` step shape: detect as findings, one numbered G round with a ➡️ recommendation, explicit write step, hand-off.
- Research notes in `research/harness-setup-practices.md`: official guidance and the AGENTS.md evaluation (keep context files minimal, write only what cannot be inferred, one canonical file, pointers over inlined facts), and a past project's setup frictions (gates that differed from CI, G1 blind without a runtime, a thin scope sweep, an environment nobody set up).

## Files

- `SKILL.md` - the steps.
- `assets/pointer-map.md` - the docs-map rows and the precedence line for `AGENTS.md`.
- `assets/readme-template.md` - the human README.
- `assets/checklist-seeds.md` - the shape and starter lines for the three checklists.

## Design choices

- Detect first, ask second: the questions are limited to decisions (verify-only areas, runtime, review, non-negotiables, never-do rules).
- `[gates] full` equals the command CI runs; the HOW commands in `AGENTS.md` are checked against the config.
- A hard rule becomes a `[permissions]` entry or a hook, never a line of prose.
- `AGENTS.md` stays under 150 lines; `CLAUDE.md` is one import line.
- Existing content is never overwritten: it gets a proposed diff.
- A fresh subagent reads only `AGENTS.md` and `README.md` and must find the vision, the test commands and the next ticket.

## Tested

- Eval suite in `evals/` (8 cases, 74 checks): with the skill every check passes; mean gain +0.36 over no skill. The grader agreed with a hand review on 16 of 16. The break test caught 9 of 10 deliberate breaks; `root-globs` is accepted (the practice repo has no root file to act on). Details in `evals/README.md`.
- Not yet run on a real repo: `pdfacilitator` has no harness installed.

## Next

- Run it on `pdfacilitator` (harness not installed there yet) and record the result.
- Once it works, copy it into `workflow/template/.claude/skills/` and change the installer's next steps to "run `/harness-setup`".
- Open: whether the 150-line cap fits the shipped ticket-loop section, which is already long.
