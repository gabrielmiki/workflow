---
name: system-sketch
description: Draft a high-level sketch of a system from its VISION.md, one view at a time (context, use cases, runtime, deployment, quality), reviewed on an HTML board, before the PRD.
disable-model-invocation: true
---

# /system-sketch

Produce `docs/sketch/` the author approves: a few views that show the system before its PRD is written, so the PRD interview starts from a concrete picture instead of a blank page.
Each view is a Mermaid diagram plus an element list, drawn from the approved VISION.md and refined with the author on a review board.

The author owns every decision.
A fact is about the past or present (what the ERP offers, who sends files today); a decision is about what the system should do.
Facts in the repo or the vision are your job: look them up rather than asking.
Facts only the author knows are asked with no recommended answer.

## Steps

### 1. Read what exists

Read VISION.md, `GLOSSARY.md`, any earlier `docs/sketch/` files, and the README, CLAUDE.md or AGENTS.md.
If there is no VISION.md, tell the author to run `/project-vision` first and stop.
If its status is `draft`, say so in your first message and carry on: the sketch's README marks it, and its vision changes go back to `/project-vision` before the PRD.

Decide the view list: context, use cases, runtime, and quality always; deployment only when a vision item is about location, devices, network, offline use, or where data may live.
An approved view file already on disk is kept; its view is reopened only when the author asks.
Your first message names the view list and why deployment is in or out.

Done when you can name every vision ID (purpose, users, S, P, NG, C, Q) and the view list.

### 2. Sketch each view

Take the views in order: context, use cases, runtime, deployment (when on the list), quality.
Each later view builds on the IDs of the approved earlier ones, so finish one view before starting the next.
For each view, run the review loop below with that view's section of [`views.md`](views.md).

Done when every view on the list has an approved file in `docs/sketch/`.

### 3. Cross-check

Check the approved views against each other:

- every A and E in the use case, runtime and deployment views exists in the context view;
- every use case is handled by at least one runtime part;
- every E has an "if unavailable" line;
- every quality scenario traces to a vision item and to a part or use case;
- every A, X, E, and data set is named with its `GLOSSARY.md` term.

Put every failure on one cross-check board (`06-cross-check-r<n>.html`): the passing checks, each failure with the views it touches, and one G question per failure.
On the author's answers, edit the approved view files directly; a failure the author chooses to leave becomes an item in that view's Open for the PRD.
An answer in a later view often makes a line in an earlier one stale (a runtime, a place, a number): search the earlier files for it.

Done when every check passes or is recorded as open.

### 4. Write the index

Fill [`assets/sketch-readme-template.md`](assets/sketch-readme-template.md) into `docs/sketch/README.md`: the view table, every view's Vision changes, and every view's Open for the PRD, collected.

Then tell the author, in the conversation:

- the vision changes, to apply with `/project-vision` (revise mode); the sketch never edits VISION.md;
- the terms the sketch added to `GLOSSARY.md`;
- that `prd-elicitation` comes next and reads `docs/sketch/` as existing material.

Leave committing to the author.

Done when the README lists every view file and every collected item.

## The review loop

Every view goes through rounds on an HTML board that the author answers in the browser.

1. **Draft.** Write the view's Mermaid source, element list, cards (when the view has them), reasons, Vision changes, and Open for the PRD.
   Every element traces to a vision ID, an earlier view's ID, or an author answer; mark the rest `guess`.
2. **Build the board.** Make a scratch folder outside the target repo (for example `${TMPDIR:-/tmp}/system-sketch/<repo-name>/`) and copy [`assets/board-template.html`](assets/board-template.html), [`assets/mermaid.min.js`](assets/mermaid.min.js) and [`assets/usecase.js`](assets/usecase.js) into it.
   Name the copy `<nn>-<view>-r<round>.html`: every round is a new file, because an edited whiteboard keeps showing its saved copy of the old diagram.
   Fill only its two slots, as its header comment says; escape `<` and `&` in the Mermaid slot.
3. **Open it.** End the previous round's board with `npx -y lavish-axi end <previous board>`, then run `npx -y lavish-axi <board>`.
   Your next message gives the author the URL and one line per change since the last round.
4. **Wait.** Run `npx -y lavish-axi poll <board>` and leave it running until it returns the author's feedback.
5. **Apply.** Feedback arrives in three kinds, and every item gets an outcome:
   - form answers (tag `sketch-round`): one per question id;
   - comments on text: the comment plus the element it points at;
   - whiteboard edits (tag `whiteboard`): an edit summary; open its PNG preview only when the summary is not enough, and apply the edits to the Mermaid source.
   A comment or edit whose target or meaning is unclear changes nothing: ask about it in the next round.
   A "change" with no note is reopened with concrete options.
   An answer that contradicts a vision line goes into Vision changes, with the proposed new wording.
6. **Next round or approval.** Ask the **frontier**: every open decision whose prerequisites are settled.
   Number questions with G, continuing across views from the highest G used; a reopened question keeps its G number, marked reopened.
   A round holds at most 6 questions, reopened ones included: count them before building the board, and move the rest to the next round.
   Each question carries a recommended answer, worded so "yes" accepts it; the board shows it on a ➡️ line, which is your proposal, never the author's answer.
   A question whose options shape later work (a number, a boundary, a place where data lives) shows every option's **trade-off**: what it makes easier and what it makes harder, like choosing two of consistency, availability and partition tolerance.
   When a trade-off or a number depends on facts about the world (what users have, what a library or platform can do, what the market expects), run Research first.
   When no question is left, build the approval board (an empty `questions` list).
7. **Approve.** Only an explicit "approve" approves; a "change" starts another round.
   On approval, write `docs/sketch/<nn>-<view>.md` in the shape of [`assets/view-template.md`](assets/view-template.md) with [`scripts/write_view.py`](scripts/write_view.py) (it reads the approved board), and close the board with `npx -y lavish-axi reply <board> --agent-reply "Approved: <file>"`.

## Research

Research settles the facts a question depends on, so its options and trade-offs rest on evidence.

1. Propose it in the conversation: the questions, the G question each one feeds, and the brief each subagent receives; then wait for the author's go.
2. Run one subagent per question. Each brief carries the question as an open question (what is viable, what each option makes easier and harder), primary sources only, and the return format: a 3-5 sentence answer, an option | makes easier | makes harder | evidence table, and each claim with its source URL and date, unverified claims labelled.
3. Write the findings to `docs/sketch/research.md`, one section per question with finding IDs (`R1`, `R2`).
4. Build the question's options and trade-offs from the findings, and cite them on the board's evidence line.

Done when every option on the board traces to a finding, or the author declines research and answers without it.

## Glossary

Element names are the project's vocabulary, shared with VISION.md, the PRD, and the code.
In step 1, load the `mattpocock-skills:domain-modeling` skill with the Skill tool and apply it to every view, with these changes:

- Name actors, outside systems, data sets, and the things use cases act on with their `GLOSSARY.md` term.
- A name with no glossary term, or a feedback word that clashes with one, becomes a G question on the next board, with a recommended term.
- On a view's approval, add the terms it settled to `GLOSSARY.md` in that skill's format.
  A term the vision already uses keeps its meaning; a different meaning goes into Vision changes.
- Glossary terms are domain words: runtime parts, places, and technology stay in the view files.
- Offer no ADRs: structure and technology go to Open for the PRD, and ADRs start at the architecture step, after the PRD.

## Writing rules

- One sentence per line in the view files; plain hyphens.
- The Source column cites vision IDs, earlier view IDs, or "author"; G numbers stay in the conversation.
- IDs stay stable once a view is approved: a removed element leaves a gap, and new elements take the number above the highest used.
- The sketch shows what the system does and where; technology names, schemas and file layouts go to Open for the PRD.
