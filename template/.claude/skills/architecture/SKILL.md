---
name: architecture
description: Design and document the architecture from the approved PRD and docs/sketch/, behavior first, then prototypes, then module, C&C and allocation views and MADR ADRs, in docs/architecture/.
disable-model-invocation: true
---

# /architecture

Produce `docs/architecture/` the author approves: the design that turns the PRD's requirements into parts an AI coding agent can build one ticket at a time.
The **destination** is a package from which every FR and NFR can be cut into tickets with no design decision left open: each ticket names its module, its interfaces, its test surface, and the ADRs it must respect.

The work runs from behavior to structure.
Behavior traces (sequence diagrams) and state machines show how the system must act; prototypes let the author see, do and observe that behavior; the module, C&C and allocation views are then drawn so every traced message has a part that sends it, a connector that carries it, and a place it runs.
Each view follows *Documenting Software Architectures*: a primary presentation with a key, an element catalog, and rationale.

The author owns every decision.
A fact is about the past or present (what the ERP's API offers today, which runtime the team already hosts); a decision is about what the system should be (whether parsing runs in its own process).
Facts in the repo, the vision, the sketch, or the PRD are your job: look them up and state them as findings.
Facts only the author knows are asked with no recommended answer.

## Step 1: read and check

1. Read VISION.md, `docs/sketch/` (README first), `docs/prd/`, `GLOSSARY.md`, `docs/adr/`, any earlier `docs/architecture/` files, `.harness/config.toml`, `.harness/checklists/`, `AGENTS.md` or CLAUDE.md, and the existing code tree.
2. Check the inputs:
   - no PRD, or a PRD with `status: draft`: tell the author to finish `prd-elicitation` first, and stop;
   - a PRD whose Vision changes are not yet in VISION.md: name them, tell the author to apply them with `/project-vision` (revise mode), and stop;
   - an existing `docs/architecture/README.md`: resume from its Decisions so far and Not yet specified, and reopen an approved file only when the author asks.
3. Collect the first **frontier**: the PRD's Open for architecture, the sketch's Open for the PRD items the PRD left open, and the PRD's open questions.

Done when you can list every UC, QS, FR and NFR id, the open design questions, and what the sketch already fixes (A, E, runtime parts, N).

## Step 2: orient

Ask one round in the chat, numbered from G1 like every other round:

- **Destination**: one line on what the approved package lets the tickets do, with the default from this file's intro as the recommendation.
- **Drivers** (DRV): the requirements that shape the architecture most, ranked: the 1-3 use cases that matter most, the quality scenarios and NFRs that constrain structure, and the vision's hard constraints (C).
- **Depth**: a full package, or a light one when the frontier holds no real design question (a bounded feature on an existing architecture): the light package skips the views the change leaves untouched.
- **Out of scope**: what this package will not design, with each item's reason.

Each question carries your recommended answer, worded so "yes" accepts it:

```
❓ **G1** - **<title>**: <question, with options when there are any>

➡️ <recommended answer>
```

The ➡️ line is your proposal, never the author's answer.

Then stop and wait for the author's answers.
On their answers, write `docs/architecture/README.md` from [`assets/readme-template.md`](assets/readme-template.md) with `status: draft`: it is the index a later session resumes from.

Done when destination, drivers, depth and out of scope are fixed by the author and the README is on disk.

## Step 3: behavior, global to granular

Draw each item with its section of [`views.md`](views.md), through the review loop below, in this order:

1. a system-level sequence (SEQ) per driver use case: actors and outside systems against the system as one lifeline, the normal flow and the use case's exceptional flows;
2. the same sequences across the sketch's runtime parts as lifelines: each message is a candidate operation, each lifeline a candidate component;
3. a state machine (ST) for every glossary entity with a lifecycle, and for every part whose legal actions depend on its state;
4. granular sequences for the risky interactions: each outside system's failure, retries, ordering, concurrency.

Earlier items are approved before later ones build on their ids.

Done when every driver use case has an approved SEQ, every entity with a lifecycle has an approved ST, and every outside system's failure appears in a sequence.

## Step 4: prototype

A prototype settles what paper cannot: what the user sees, does, and observes as the approved state machines run.
Offer one for every user-facing flow that spans more than one state, and for any question reopened twice on a board.
Follow [`prototype.md`](prototype.md) for each one the author accepts.

Every "that should not be possible" moment changes a SEQ or an ST: reopen it on the next board.

Done when every accepted prototype has the author's verdict in `docs/architecture/prototypes.md`, and every diagram it changed is approved again.

## Step 5: structure

Load the `mattpocock-skills:codebase-design` skill with the Skill tool, and use its vocabulary (module, interface, seam, adapter, depth, the deletion test, the dependency categories) in the module view.
Its rule against the word "component" does not apply here: component and connector are the C&C view's terms, and `mapping.md` relates them to modules.
A module's **test surface** is the interface its tests call, which fills the harness's `Seam:` line on each acceptance criterion; every module has one, even when its tests run against a real local stand-in.
A seam keeps `codebase-design`'s meaning: the place an adapter is swapped, drawn only where something varies across it.

Draw each view with its section of [`views.md`](views.md), through the review loop, in this order:

1. C&C view: components and connectors refined from the sketch's runtime parts;
2. module view: modules, their uses (the dependency map), the data model, and one file per module with its interfaces, test surface and seams;
3. allocation view: deployment, the repo layout, and each module's harness area;
4. `mapping.md`: components to modules to nodes, and every FR, NFR, UC and QS to the elements that serve it.

When two or more interfaces are a real choice for a module, run `codebase-design`'s Design It Twice and ask the options as one G question with their trade-offs.

Done when every view is approved and `mapping.md` is written.

## Step 6: cross-check

Check the approved files against each other, the **loop back** from structure to behavior:

- every SEQ lifeline is a component, and every SEQ message travels on a connector;
- every ST belongs to exactly one module;
- every component maps to modules, every module to one area, and no two modules share a path glob;
- every outside system has an adapter interface, and every module has a test surface;
- every FR, NFR, UC and QS maps to at least one element, and every module traces to a requirement;
- every prototype verdict shows in the diagrams it changed;
- every name is the `GLOSSARY.md` term for its concept.

Put every failure on one cross-check board: the passing checks, each failure with the files it touches, and one G question per failure.
On the author's answers, edit the approved files directly; a failure the author chooses to leave becomes an item in the README's Not yet specified.

Done when every check passes or is recorded as open.

## Step 7: hand off

Fill the README's For the harness section: the lines to add to `AGENTS.md` (an architecture pointer, one WHY line per ADR that changes how code is written), to `.harness/config.toml` (`[areas.*]` paths, `[runtime]`, a dependency lint in `[gates]` when one fits), and to `.harness/checklists/review-focus.md` (one invariant per ADR or quality scenario a reviewer can check).
Show the README and ask the author to approve.
Only an explicit "approve" approves; silence or a change request starts another round.
On approval, change only the README's `status` to `approved` and `date` to today.

Then tell the author, in the conversation:

- the ADRs in `docs/architecture/adr-proposed/` to move into `docs/adr/`, and the For the harness lines to apply, all in the architecture PR;
- the upstream changes, to apply with `/project-vision`, `/system-sketch` or `prd-elicitation`;
- that the architecture PR merges before the first ticket PR, because the PR review trusts only documents already in the base branch;
- that `ticket-generator` comes next and reads `docs/architecture/` with the PRD.

Leave committing to the author.

Done when the author has said yes and the files on disk match what they approved.

## The review loop

Every diagram (SEQ, ST, each view) goes through rounds on an HTML board that the author answers in the browser; the orient round and the hand-off stay in the chat.

1. **Draft.** Write the item from its section of [`views.md`](views.md).
   Every element traces to a PRD, sketch, driver or ADR id, or an author answer; mark the rest `guess`.
2. **Build the board.** Make a scratch folder outside the target repo (for example `${TMPDIR:-/tmp}/architecture/<repo-name>/`) and copy [`assets/board-template.html`](assets/board-template.html) and [`assets/mermaid.min.js`](assets/mermaid.min.js) into it when they are not already there.
   Name the copy `<nn>-<item>-r<round>.html`: every round is a new file, because an edited whiteboard keeps showing its saved copy of the old diagram.
   Fill only its two slots, as its header comment says; escape `<` and `&` in the Mermaid slot.
3. **Open it.** End the previous round's board with `npx -y lavish-axi end <previous board>`, then run `npx -y lavish-axi <board>`.
   Your next message gives the author the URL and one line per change since the last round.
4. **Wait.** Run `npx -y lavish-axi poll <board>` and leave it running until it returns the author's feedback.
5. **Apply.** Feedback arrives as form answers (tag `arch-round`), comments on text, and whiteboard edits (tag `whiteboard`); every item gets an outcome.
   A comment or edit whose target or meaning is unclear changes nothing: ask about it in the next round.
   A "change" with no note is reopened with concrete options.
   An answer that contradicts a vision, sketch or PRD line goes into the item's upstream changes, with the proposed new wording.
6. **Next round or approval.** Ask the frontier: every open decision whose prerequisites are settled.
   Number questions with G, continuing from the highest G used in the run; a reopened question keeps its G number, marked reopened.
   A round holds at most 6 questions, reopened ones included: count them before building the board, and move the rest to the next round.
   Each question carries a recommended answer, worded so "yes" accepts it; the board shows it on a ➡️ line, which is your proposal, never the author's answer.
   A question whose options shape later work (a process boundary, a store, a protocol, a technology) shows every option's trade-off: what it makes easier and what it makes harder.
   When a trade-off depends on facts about the world (what a library, platform or API can do), run Research first: your next message is the research proposal alone.
   When no question is left, build the approval board (an empty `questions` list).
7. **Approve.** Only an explicit "approve" approves; a "change" starts another round.
   On approval, write the item's file in `docs/architecture/` from its template, add its row to the README's Files and a D line for each decision it settled, and close the board with `npx -y lavish-axi reply <board> --agent-reply "Approved: <file>"`.

An open item whose question cannot be stated precisely yet stays in the README's Not yet specified, marked with how it will resolve: a G question, research, a prototype, or a task the author does (getting API access, looking at real data).
An answer that invalidates an approved file reopens that file on the next board.

## Research

Research settles the facts a question depends on, so its options and trade-offs rest on evidence.

1. Propose it in the conversation: the questions, the G question each one feeds, and the brief each subagent receives; then wait for the author's go.
2. Run one subagent per question. Each brief carries the question as an open question ("what delivery guarantees does the queue offer?", not "check that it offers exactly-once"), primary sources only, and the return format: a 3-5 sentence answer, an option | makes easier | makes harder | evidence table, and each claim with its source URL and date, unverified claims labelled.
3. Write the findings to `docs/architecture/research.md`, one section per question with finding IDs (`F1`, `F2`); append when the file exists, continuing from the highest F.
4. Build the question's options and trade-offs from the findings, and cite them on the board's evidence line.

Done when every option on the board traces to a finding, or the author declines research and answers without it.

## Decisions and ADRs

Log every design decision as it is made, as a D line in the README's Decisions so far: what was chosen, over what, and the file that shows it.
A decision becomes an ADR when it passes all three tests: hard to reverse, surprising to a reader without its context, and the result of a real trade-off.
Decisions an agent would otherwise "fix" because they look odd (a duplicated table, a synchronous call where async seems obvious) pass the second test.

On the approval that settles an ADR's decision, write it with [`assets/adr-template.md`](assets/adr-template.md) to `docs/architecture/adr-proposed/NNNN-<slug>.md` with `status: proposed`, numbered from the highest number in `docs/adr/` and `adr-proposed/` plus one.
`docs/adr/` changes only through the architecture PR, so the author moves the files there.
A decision that fails a test stays a rationale line in its view.

## Glossary

Domain words stay the project's vocabulary, shared with VISION.md, the sketch, the PRD and the code.
In step 1, load the `mattpocock-skills:domain-modeling` skill with the Skill tool and apply it through the run, with these changes:

- Its challenges become G questions on the next board, like every other question, each with a recommended term.
- Name entities, states and messages with their `GLOSSARY.md` term; a domain word with no term, or one that clashes, becomes a G question.
- On an item's approval, add the domain terms it settled to `GLOSSARY.md` in that skill's format; modules, components, connectors and technology stay in the architecture files.
- ADRs follow this skill's Decisions and ADRs section and its MADR template, in place of that skill's ADR format.

## Writing rules

- One sentence per line; declarative, present tense; plain hyphens.
- IDs use the prefixes in the README template, so they never collide with the vision's, sketch's or PRD's.
- IDs renumber freely until an item's first approval; after it, a removed element leaves a gap and new ones take the number above the highest used.
- Point instead of copying: cite FR, NFR, UC, QS, DRV and ADR ids, and keep each fact in the one file that owns it.
- Keep files small enough for one ticket session: a module file about 80 lines, a view or behavior file about 150.
- G numbers and the Q&A transcript stay in the conversation; the Source column cites ids, findings, or "author".
