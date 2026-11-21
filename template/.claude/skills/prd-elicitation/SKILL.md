---
name: prd-elicitation
description: >
  Use when the user asks for a PRD, a spec or a requirements document, for a product or for a
  feature or epic. Interviews before writing anything (ask-before-generate), then writes a PRD with
  a mandatory FR/NFR register that tickets trace to.
---

# PRD elicitation

Nothing is written before the requirements are understood. The usual root cause of rework is a
thin spec, which becomes a vague AC, which costs several review rounds. This skill stops it at the
source, and its output carries a register of requirement ids that the tickets trace to.

Write the PRD in `[project] language` from `.harness/config.toml`.

## Phase 0: orient

1. Confirm the scope: a product PRD or a feature/epic PRD. It decides the id format (`FR-001` for
   a product, `FR-<epic>-01` for a feature).
2. Read what already exists, so you never ask what is written down: the existing PRDs, the ADRs,
   the design and compliance documents that `AGENTS.md` points to, and `GLOSSARY.md` if there is one.
3. Size the PRD to the problem. A bounded bug fix gets a light PRD; a cross-cutting feature, or
   one that touches sensitive data or a critical path, gets the full one.

Done when: you know the scope, what is already decided, and the depth required.

## Phase 1: the interview (ask-before-generate)

Interview in **rounds**. Each round asks the whole **frontier**: every open question whose
prerequisites are already answered. Go breadth-first across the categories first, then deeper on
each branch the answers open.

How each question is asked:
- **With a recommended answer**, worded so that "yes" accepts it. The human's job is to decide,
  not to compose.
- **Facts are your job; decisions are the human's.** Anything the repository, the docs or a quick
  read can answer, look up yourself and state as a finding. Ask only what needs a decision.
- **Ask about requirements, not architecture** ("what must it integrate with?", not "do we use a
  queue?").
- An incomplete answer gets a follow-up before the branch closes.
- For any "yes" on a sensitive area (personal data, compliance, safety, isolation), drill until the
  requirement is testable.

Categories to cover, when they apply:
- **Roles and flows**: who uses it, what each role does and decides, what each role must not do.
- **Edge cases and errors**: malformed or missing input, failure modes and how they surface,
  boundaries (sizes, rates).
- **Technical constraints**: external dependencies and how they fail, the performance envelope,
  security beyond the above.
- **Alternatives considered**: what was rejected, and why. Often the most valuable section.
- **Project categories**: every item of `.harness/checklists/elicitation.md` (the project's own
  domain questions: tenancy, regulated data, offline behaviour, critical paths).

Done when: the frontier is empty (every branch visited, no open question left) and the human
agrees nothing is missing. Write nothing of the PRD before this point.

## Phase 2: the PRD

Sections, in order:
- **Goals and Non-goals.** Non-goals are mandatory.
- **Requirements register (mandatory).** Each functional requirement as `FR-NN` and each
  non-functional one as `NFR-NN`: one sentence, testable. These ids are the spine of traceability:
  tickets list them in `traces_to`. A PRD without ids is incomplete.
- **User stories**, by role.
- **Testing decisions**: which interfaces (seams) the tests will drive, what a good test looks like
  for this feature, and prior art in the codebase to copy.
- **Data**: what is stored, its sensitivity class, isolation, protection at rest, retention.
- **Compliance and safety**: the obligations from `elicitation.md` that apply. Each one becomes a
  label that brings in the matching reviewer downstream.
- **Edge cases and error states.**
- **Alternatives considered.**
- Project-specific sections that `elicitation.md` requires (for example API contract sketches).

Point instead of copying: reference ADRs and documents by path. Keep file paths and code out of
the PRD; they go stale before the work starts.

For a feature that touches sensitive data or a critical path, the PRD names its compliance gate and
the fields that must never be logged.

Done when: every section is written and every requirement has an id and is testable.

## Handoff

Write the PRD where `AGENTS.md`'s pointer map says PRDs live. The FR/NFR ids feed `traces_to` in
the **ticket-generator** skill, and the compliance flags feed its labels. The next step is
ticket-generator.
