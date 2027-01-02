---
name: delivery-plan
description: Plan delivery from the approved PRD and docs/architecture/ as milestones that each end in a runnable demo, cut the current milestone into vertical slices and one-week iterations, and propose the branching and CI setup, in docs/plan/.
disable-model-invocation: true
---

# /delivery-plan

Produce `docs/plan/` the author approves: the order in which the approved architecture gets built, so the app runs end to end from the first milestone and every later milestone adds something a person can try.
The **destination** is a plan from which `ticket-generator` can write the current milestone's tickets with no ordering, sizing or scope question left open.

The plan has three levels:
- a **milestone** is a runnable increment with a destination ("a user can now ..."), a demo script, and an exit check;
- an **iteration** is one week of slices that land together;
- a **slice** is one vertical tracer bullet through every layer it needs, the future ticket.

Milestone 1 is always the **walking skeleton**: the thinnest real path through the top driver's sequence, startable with one command, with demo data and a local dev login, observed by a probe and one end-to-end test.

The author owns every decision.
A fact is about the past or present (how many tickets merged last week, whether `[runtime]` is set); a decision is about what the plan should be (whether sign-in is in milestone 1).
Facts in the repo, the signals log, the PRD or the architecture are your job: look them up and state them as findings.

## Step 1: read and check

1. Read VISION.md, `docs/prd/`, `docs/architecture/` (README first, then `mapping.md`, `prototypes.md`, the SEQ and ST files, `views/modules.md`, `views/allocation.md`), `GLOSSARY.md`, `.harness/config.toml`, `.github/workflows/`, any existing `docs/plan/`, and the ticket folder (`[tracker] dir`).
2. Check the inputs:
   - no PRD, or a PRD with `status: draft`: tell the author to finish `prd-elicitation` first, and stop;
   - no `docs/architecture/README.md`, or one with `status: draft`: tell the author to finish `/architecture` first, and stop;
   - an existing `docs/plan/README.md`: go to [Milestone review](#milestone-review) instead of Step 2.
3. Calibrate the cadence with [`calibration.md`](calibration.md).

Done when you can list every driver (DRV) with its SEQ and PT ids, every FR and UC with the elements `mapping.md` gives it, the module uses table, each module's area and code glob, the calibration table, today's PR wait to merge (measured with `gh` even before the first ticket), and whether `[runtime]`, a deploy workflow, demo data and a dev login exist today.

## Step 2: orient

Ask one round in the chat, numbered from G1 like every other round:

- **Destination**: the release this plan reaches, as the driver use cases a user can complete at the end, with the top-ranked drivers as the recommendation.
- **Cadence**: iteration length, parallel sessions, and slices per iteration, with the calibration table's values as the recommendation and its source named (measured, or default).
- **Branching and CI**: the setup in the README template's For the harness section, as the recommendation (fast checks before merge, the slow suite nightly on the default branch); name each line that differs from the repo's current setup, and state how long a ready PR waits to merge today, measured as in [`calibration.md`](calibration.md).
- **Walking skeleton**: which driver's sequence it runs, and how it starts, deploys or runs locally, seeds demo data, and signs in.
- **Out of scope**: what this plan will not deliver, with each item's reason.

Each question carries your recommended answer, worded so "yes" accepts it:

```
❓ **G1** - **<title>**: <question, with options when there are any>

➡️ <recommended answer>
```

The ➡️ line is your proposal, never the author's answer.
A question whose options shape later work (the skeleton's path, the branching model) shows every option's trade-off: what it makes easier and what it makes harder.

Then stop and wait for the author's answers.
On their answers, write `docs/plan/README.md` from [`assets/readme-template.md`](assets/readme-template.md) with `status: draft`: it is the index a later session resumes from.

Done when destination, cadence, branching, skeleton and out of scope are fixed by the author and the README is on disk.

## Step 3: milestones

Lay the driver use cases out as a story map: the backbone is each driver's SEQ in rank order, and under each step sit its exceptional flows, its ST transitions, and the FRs `mapping.md` gives it.
Cut the map into milestones, top to bottom:

1. **M1, the walking skeleton**: the normal flow of the top driver's SEQ through every component on its path, with fakes behind the seams of every outside system it does not need yet, plus the run kit (one-command start, demo data, local dev login, the `[runtime]` probe, the first deploy or a committed local run).
2. **Later milestones**: each one widens the running app by whole flows a user can try, never by a layer; a milestone that only adds backend, or only screens, is merged into the flow it serves.

Each milestone gets, from [`assets/milestone-template.md`](assets/milestone-template.md):
- its destination, one line in the user's words;
- the prototype it must match (PT id), or "no prototype" with the reason;
- its demo script: the PT walkthroughs' Given/When/Then lines, or steps a person follows on the running app;
- its exit check: the end-to-end test and the probe observations that prove the demo, and the author's demo verdict;
- its appetite: one or two iterations; when time runs out, scope is cut, never the appetite stretched;
- its UC, FR, SEQ and ST ids.

Chart only what you can state precisely: M1 and M2 get the full fields, and every later milestone stays one line in the README's Not yet specified, graduating when the milestone before it lands.

Present the milestones in the chat as one round of G questions, one per milestone, each with its destination and demo script on the ➡️ line; ask the rest of the map (split points, order) in the same round.
A round holds at most 6 questions, reopened ones included: count them before sending, and move the rest to the next round.
Number questions with G, continuing from the highest G used in the run; a reopened question keeps its G number, marked reopened.
Only an explicit "approve" approves the milestone list; a change starts another round.
On approval, write `docs/plan/M1-<slug>.md` and `docs/plan/M2-<slug>.md` from the template with `status: draft`, every field filled except Slices, Iterations and Parking list, and update the README's Milestones table and Not yet specified.

Done when the author has approved M1 and M2, both milestone files are on disk with empty Slices tables, and the README's Milestones table and Not yet specified match them.

## Step 4: slice the current milestone

Cut the current milestone into slices, in this order:

1. prefactoring the slices need, with no behavior change, and in M1 the run kit (one-command start, demo data, the probe), so every later slice lands on an app that starts;
2. the normal flow of each SEQ in the milestone, one slice per flow, or per step when a flow does not fit the size band;
3. each exceptional flow and each granular failure sequence;
4. each ST transition the flows above leave untested, including the refusals;
5. expand-contract triples for any change that breaks consumers.

Each slice gets a row in the milestone file's Slices table: name, what a user can see or a probe can observe when it lands, its FR and UC ids, its SEQ, ST and PT ids, its modules, its area (from the allocation view), its blockers, its size band, HITL or AFK, and its proof.
Read the size band and the slices per iteration from the README's Cadence table; a slice above the split line becomes two.
A slice is HITL when it needs the author's sign-off, a foundation or harness path, live infrastructure, or a look at a screen; the rest are AFK.
Its proof is a test, a probe observation, or "author looks", so screen and device behavior has a route.

Order the slices: blockers first, then the skeleton path, then by driver rank.
Group them into iterations of at most the planned slices per iteration, leaving the follow-up reserve free.
Within an iteration, a **parallel group** holds at most as many slices as parallel sessions, whose modules' code globs do not overlap; a slice that shares a glob with another waits for it.

Quiz the author in the chat with the slice list, exactly one line per slice in this format:

```
<n>. <slice name> - delivers: <what a user sees or a probe observes> - blocked by: <names or "none"> - <size band>, <HITL|AFK>
```

Then ask: does the granularity feel right, is each blocking edge real, should any slice be merged or split, and does each iteration end in something runnable.
Iterate until the author says "approve", then fill the milestone file's Slices table and Iterations, and update the README's Frontier: the slices with no unfinished blocker.

Done when every FR and UC the milestone claims sits in at least one slice, every slice has a size band and a proof, and the milestone file is approved.

## Step 5: hand off

Fill the README's For the harness section with the lines this plan needs before M1's first ticket: `[runtime]` and `[areas.*]` in `.harness/config.toml`, the fast required checks and the nightly job, `docs/plan/**` in `extra_harness_paths` so a ticket cannot edit the plan, and the workflow changes the branching answer chose.
Show the README and ask the author to approve.
Only an explicit "approve" approves; silence or a change request starts another round.
On approval, change only the README's `status` to `approved` and `date` to today.

Then tell the author, in the conversation:
- the For the harness lines, to apply in a harness PR that merges with the plan before the first ticket PR;
- that `ticket-generator` comes next, for the current milestone's slices only, in the plan's order;
- that the author approves the milestone's acceptance criteria as one batch at `/ticket-normalize`, before the first slice starts;
- that follow-ups found during the milestone go to its Parking list, and are sorted at the milestone review;
- that `/delivery-plan` runs again when the milestone's exit check passes or its appetite runs out.

Leave committing to the author.

Done when the author has said yes and the files on disk match what they approved.

## Milestone review

Run when `docs/plan/README.md` exists: at a milestone's end, when its appetite runs out, or when the author asks.

1. **Demo.** Ask the author to run the demo script on the running app, and record their verdict in the milestone file; a failed step becomes a slice in the same milestone.
2. **Measure.** Recalibrate with [`calibration.md`](calibration.md) and update the Cadence table; name every value that moved.
3. **Sort the parking list.** Collect the milestone's Parking list and every ticket that belongs to no milestone; ask one G question per item, with one outcome recommended: a slice in this milestone, a slice in the next, Not yet specified, Out of scope, or drop.
4. **Graduate the fog.** Give the next milestone in Not yet specified the full fields of Step 3, ask it as a round, write its file on approval as in Step 3, and keep M+1 charted ahead of the current one.
5. **Slice** the new current milestone with Step 4, and hand off with Step 5.

A milestone whose appetite ran out closes with what landed; its unfinished slices go through the parking list like any follow-up.

Done when the closed milestone has its verdict, every parked item has an outcome, and the new current milestone is approved.

## Writing rules

- One sentence per line; declarative, present tense; plain hyphens.
- Refer to milestones and slices by name in everything the author reads; ids ride inside the name (`M1 Walking skeleton`, `M1-S03 Sign in with the dev login`).
- Slice ids are `M<n>-S<nn>`, numbered in plan order; after the milestone's approval a removed slice leaves a gap, and a new one takes the number above the highest used.
- Point instead of copying: cite FR, UC, DRV, SEQ, ST, PT, MOD and ADR ids, and keep each fact in the file that owns it.
- G numbers and the Q&A transcript stay in the conversation; the plan records outcomes.
