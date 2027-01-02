# Prototype

A prototype is a throwaway page that answers one question about a user-facing flow: does the approved behavior feel right when the author sees, does, and observes it?
It runs the approved state machine, so it tests the diagrams themselves, not a second model of them.

## 1. State the question

Write one paragraph: the question, the ST and SEQ ids it tests, and the FR ids it serves.
A question about how the flow behaves takes one screen per state; a question about how it looks takes 2-3 screen variants that differ in structure (layout, what comes first, the main action), never only in colour or wording.

## 2. Fill the template

Copy [`assets/prototype-template.html`](assets/prototype-template.html) into the scratch folder as `PT-NN-<slug>.html` and fill only its DATA slot, as its header comment says:

- **machine**: the ST's states and transitions, with state and event names copied from the diagram; each transition's `observes` line is what the user or a probe can see afterwards (a message, a notification, a record, a reply from an outside system);
- **events**: one label per event, in the words the user would use: this is what the user does;
- **screens**: per state, a few lines of what the user sees, as a rough wireframe; one variant, or 2-3 when the look is the question;
- **walkthroughs**: one per SEQ the prototype tests, its steps the SEQ's messages as events, plus one walkthrough that tries something the ST should refuse.

The template runs the machine with a pure function and refuses an event the state does not allow.
A walkthrough step the machine refuses shows as a mismatch: the SEQ and the ST disagree, and one of them changes.

## 3. Hand it over

Open it with `open <file>` (or the platform's equivalent), and give the author its path, the question, and one line per walkthrough.
Then stop and wait for the author's verdict.

The interesting moments are the author's "that should not be possible" and "I expected X": each one becomes a G question on the next board of the SEQ or ST it touches.
When the look is the question, the author picks the variant; record their choice and their reason.
A new event or walkthrough the author asks for goes into the same file as a new round, `PT-NN-<slug>-r<n>.html`.

## 4. Record the verdict

Write a `## PT-NN <title>` section in `docs/architecture/prototypes.md`:

- the question, and the ST, SEQ and FR ids;
- the verdict, in the author's words, and the chosen variant when there were several;
- each walkthrough as Given/When/Then lines, which tickets can reuse as acceptance criteria;
- the files changed by the verdict, by id;
- where the prototype file is kept: the scratch path, or `docs/architecture/prototypes/PT-NN-<slug>.html` when the author wants it in the repo.

The prototype stays evidence, never product code: it lives in the scratch folder or under `docs/architecture/prototypes/`, outside every area's code paths, and tickets build the real code from the views.

Done when the author has given a verdict, it is recorded, and the diagrams it changed are back on a board.
