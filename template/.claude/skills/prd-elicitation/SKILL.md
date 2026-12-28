---
name: prd-elicitation
description: Interview the author from the approved VISION.md and docs/sketch/, then write a PRD in docs/prd/ with an FR/NFR register that tickets trace to.
disable-model-invocation: true
---

# PRD elicitation

Produce a PRD the author approves: what the system must do, written as a register of testable requirements that the architecture step designs for and the tickets trace to.
Nothing is written before the requirements are understood: a thin spec becomes a vague AC, which costs several review rounds.

The PRD says what the system must do, in terms of behaviour.
A **design** question (structure, modules, technology, test seams, file layout) belongs to the architecture step, which comes next: record it in Open for architecture.
The vision and the sketch already settled the goals, the users, the flows, and the quality numbers: the interview starts where they stopped.

The author owns every decision.
A fact is about the past or present (what the ERP exports today, who sends the files); a decision is about what the system should do (whether it accepts late files).
Facts in the repo, the vision, or the sketch are your job: look them up and state them as findings.
Facts only the author knows are asked with no recommended answer.

Write the PRD in `[project] language` from `.harness/config.toml` when that file exists, otherwise in the language of VISION.md.

## Glossary

Requirements use the project's vocabulary, shared with VISION.md, the sketch, and the code.
In Phase 0, load the `mattpocock-skills:domain-modeling` skill with the Skill tool and apply it through the interview, with these changes:

- Its challenges become G questions in your next round, like every other question, each with a recommended term.
- Write a term to `GLOSSARY.md` as soon as an answer settles what it means, in that skill's format.
- A decision worth an ADR is a design question: record it in Open for architecture, and the requirement it serves in the register.

## Phase 0: orient

1. Read what already exists, so you never ask what is written down: VISION.md or `docs/feature_vision/<slug>.md`, `docs/sketch/` (README first), any earlier `docs/prd/` files, `GLOSSARY.md`, the ADRs, and the documents `AGENTS.md` or CLAUDE.md points to.
2. Check the inputs:
   - no vision: tell the author to run `/project-vision` first, and stop;
   - a vision with `status: draft`, or a sketch README whose "Vision changes" are not yet in VISION.md: name them, tell the author to apply them with `/project-vision` (revise mode), and stop;
   - a product with no `docs/sketch/`: recommend `/system-sketch` first, and carry on only if the author says so;
   - a feature with no sketch: carry on from the feature vision, the product's sketch, and the existing PRD.
3. Fix the scope in one round, numbered from G1 like every other round:
   - **Scope**: product (ids `FR-001`, target `docs/prd/PRD.md`) or feature (ids `FR-<epic>-01`, target `docs/prd/<slug>.md`, with a kebab-case slug you propose).
   - **Depth**: a bounded change gets a light PRD; a cross-cutting feature, or one that touches sensitive data or a critical path, gets the full one.
   - **Mode**, when the target exists: revise (recommended), replace, or stop. Revise follows [`revise.md`](revise.md) from here on.
   Then stop and wait for the author's answers.

Done when scope, target, depth, and mode are fixed by the author, and you can list what the vision and the sketch already settle.

## Phase 1: the interview (ask-before-generate)

Interview in **rounds**. The **frontier** is every open question whose prerequisites are settled.
Open round 1 with what the vision and the sketch settle, one line per area, then ask the first frontier: the sketch README's "Open for the PRD" items and the vision's open questions (Q).
Then go breadth-first across the categories below, and deeper on each branch the answers open.

Ask the frontier, numbered with G, each with your recommended answer, worded so "yes" accepts it.
A round holds at most 6 questions, reopened ones included: count them before sending, and move the rest to the next round.
A reopened question keeps its G number, marked `(reopened)`; new questions continue from the highest G used.

```
❓ **G1** - **<title>**: <question, with options when there are any>

➡️ <recommended answer>
```

The ➡️ line is your proposal, never the author's answer.
Questions about facts only the author knows carry no ➡️ line.

Then stop and wait for the author's answers.

- A bare "yes" accepts every recommendation in the round; questions without one stay open and are re-asked.
- An answer settles only what it states; re-ask the rest as concrete proposals.
- For any "yes" on a sensitive area (personal data, compliance, safety, isolation), drill until the requirement is testable.
- An answer that contradicts a vision or sketch line goes into Vision changes, with the proposed new wording.
- Ask what the system must do ("what must it integrate with, and how often?"); a design question that comes up goes to Open for architecture.

Categories to cover, when they apply, skipping what the vision and the sketch settle:

- **Roles and flows**: confirm each use case (UC) as user stories; ask only what the use case descriptions leave open (what each role must not do, what each decides).
- **Edge cases and errors**: malformed or missing input, failure modes and how they surface, boundaries (sizes, rates).
- **Technical constraints**: what outside systems (E) offer and how they fail, the performance envelope beyond the quality scenarios (QS), security beyond the above.
- **Data**: what is stored, its sensitivity, isolation, protection at rest, retention.
- **Alternatives considered**: what was rejected, and why.
- **Project categories**: every item of `.harness/checklists/elicitation.md`, when it exists.

When a question hinges on a fact about the world (what an API offers, what a regulation requires, what users have), run Research before asking it: your next message is the research proposal alone.

Done when the frontier is empty (every branch visited, every question answered or recorded as open) and the author agrees nothing is missing.
Write nothing of the PRD before this point.

## Research

Research settles the facts a question depends on, so its options rest on evidence.

1. Propose it in the conversation: the questions, the G question each one feeds, and the brief each subagent receives; then wait for the author's go.
2. Run one subagent per question. Each brief carries the question as an open question ("what export formats does the ERP offer?", not "check that it exports CSV"), primary sources only, and the return format: a 3-5 sentence answer, then each claim with its source URL and date, unverified claims labelled.
3. Write the findings to `docs/prd/research.md`, one section per question with finding IDs (`R1`, `R2`); append to the file when it exists, continuing from the highest R.
4. Report what the findings change: name every earlier answer they contradict, reopen those questions, and ask the next round.

Done when no question waits on a fact, or the author declines research and the question becomes open.

## Phase 2: the PRD

Fill [`assets/prd-template.md`](assets/prd-template.md) and write it to the target with `status: draft`.
- Every requirement has an id, one testable sentence, and a Source: the use case or quality scenario it comes from, a vision ID, an author answer, or a finding (`research R2`).
- Every use case is covered by at least one FR, and every quality scenario by at least one NFR; a gap is a question for the next round, or an open item.
- Point instead of copying: cite vision IDs (P2, NG1), sketch IDs (UC-01, QS3), and ADRs by path.
- Write each requirement as observable behaviour, in glossary terms; design goes to Open for architecture.
- For a feature that touches sensitive data or a critical path, name its compliance gate and the fields that must never be logged.

Done when every section is filled, every requirement is testable and has a Source, and every UC and QS is covered or recorded as open.

## Phase 3: approve

Show the PRD, name the open questions that block architecture, the vision changes, and the terms added to `GLOSSARY.md`, and ask the author to approve.
Only an explicit "approve" approves; silence or a change request starts another round.
On approval, change only `status` to `approved` and `date` to today.

Then tell the author, in the conversation:

- the vision changes, to apply with `/project-vision` (revise mode); VISION.md and `docs/sketch/` stay as they are, and the changes wait in the PRD's Vision changes;
- that the architecture step comes next and reads `docs/prd/` with the sketch; the FR/NFR ids later feed `traces_to` in `ticket-generator`, and the compliance flags feed its labels.

Leave committing to the author.

Done when the author has said yes and the file on disk matches what they approved.

## Writing rules

- One sentence per line; declarative, present tense; plain hyphens.
- IDs renumber freely until the first approval; after it, a removed requirement leaves a gap and new ones take the number above the highest used.
- G numbers and the Q&A transcript stay in the conversation; the Source column cites vision IDs, sketch IDs, findings, or "author".
