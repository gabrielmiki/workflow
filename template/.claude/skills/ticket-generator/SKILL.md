---
name: ticket-generator
description: >
  Use when docs/plan/ has an approved current milestone and the user asks for its tickets. Turns
  each slice of that milestone into one traceable ticket, in the plan's order, with the design's
  modules, interfaces and ADRs, validated by `h ticket validate`. It never invents a requirement
  or a slice; a gap becomes a visible ASSUMPTION or a note back to the plan.
---

# Ticket generator

Turn the current milestone's slices into tickets a fresh session can pick up cold and build test-first.
Each ticket is one slice: it traces to requirement ids, names the design elements it touches, and carries Gherkin acceptance criteria that can fail.
This closes the chain `FR/NFR/UC → slice → ticket → AC → test tagged @ac(<ID>:AC-NN)`.

The slicing, the order, the size and the dependencies are already decided in `docs/plan/`; this skill writes them down as tickets and checks them, and every decision it finds missing goes back to the author.
The PRD, `docs/architecture/` and `docs/plan/` are its sources: it reads them and leaves them unchanged.

Write the tickets in `[project] language` from `.harness/config.toml`; field names stay in English.

## Gate: only from an approved plan

Read `docs/plan/README.md` and take the current milestone from its `current_milestone`.
Stop and tell the author which step to finish when any of these holds:
- the PRD has no requirements register (`FR-NN` / `NFR-NN`): finish `prd-elicitation`;
- `docs/architecture/README.md` is missing or has `status: draft`: finish `/architecture`;
- `docs/plan/README.md` is missing or has `status: draft`, or the current milestone's file has an empty Slices table: finish `/delivery-plan`.

A missing detail with an obvious boundary becomes an `ASSUMPTION: <…>` line on the ticket: a prompt for the reviewer, not a fact.

## Step 1: read

Read, for the current milestone:
1. its file `docs/plan/M<n>-<slug>.md`: Destination, Demo script, Exit check, Slices table, Iterations;
2. the README's Cadence table (size bands and split line), Frontier, and For the harness section;
3. every id the Slices table cites: the FR, NFR and UC entries in the PRD; the SEQ, ST and PT files in `docs/architecture/`; each module's file in `docs/architecture/modules/` (interfaces, test surface, seams); the ADRs those modules must respect; `GLOSSARY.md`.

Done when, for every slice row, you can name its flows, its state transitions, its prototype walkthrough, its modules with their test surfaces and seams, and its ADRs.

## Step 2: check the slices

Each slice row becomes exactly one ticket, in the order of the Slices table.
Check every row against these rules:
- **Tracer bullet.** It delivers something a person can do or see, or a probe can observe, through every layer it needs; a row that builds one layer for later rows is cut by layer.
- **Demo.** You can write its demo line (see Step 3); a row with no answer to "what can a person do or see when this lands?" is cut by layer. Prefactoring and expand-contract rows are the exception: their demo is "everything works as before, all tests pass".
- **Size.** Its size band is at or below the README's split line, and its work fits one fresh session.
- **Too small.** Two rows that each deliver nothing alone, only together, should be one slice.
- **Expand-contract.** Each migrate batch keeps the suite green on its own; one that cannot needs a smaller batch.
- **Blockers.** Each "Blocked by" names a slice that really gates it, and two slices whose modules' code globs overlap are ordered by a blocker.
- **Harness paths.** Work on `.harness/`, `.github/workflows/`, or any path in the README's For the harness section belongs to the harness PR; the ticket keeps only the app side.

A row that breaks a rule is reported, never fixed here: re-slicing, merging or reordering is the plan's decision.
When any row breaks a rule, your next message is the report alone, one line per problem, in this format:

```
<slice name> - <rule> - <what is wrong> - suggested fix in the plan: <fix>
```

Then ask the author to choose: run `/delivery-plan` to fix the plan, or write the tickets as planned. Stop and wait.

Done when every row passes, or the author has said to write them as planned.

## Step 3: write the tickets

Write one ticket per slice row, in the order of the Slices table, so blockers come before the tickets they block.

With a local tracker (`[tracker] kind = "local"`), each ticket is one file, `<dir>/<ID>.md`, with TOML front-matter between `+++` lines:

```markdown
+++
id           = "ACME-12"
title        = "M1-S03 Lend a book from the desk screen"   # the slice name, id included
type         = "story"                  # story | task | bug; prefactoring is a task
area         = "desk"                   # the slice row's Area
traces_to    = ["FR-12", "UC-02"]       # the slice row's Traces: FR- / NFR- / UC- ids
complexity   = "medium"                 # from the size band: S simple, M medium, L complex
dependencies = ["ACME-10"]              # the tickets of the slices in "Blocked by"
labels       = ["milestone:M1", "afk"]  # milestone, the slice row's Mode (hitl | afk), reviewer labels
assumptions  = ["ASSUMPTION: the due date counts calendar days"]
+++

## Description
What a person can do once this lands, and why, in the glossary's words.

## Milestone
- Milestone: M1 <name> - <its destination>
- Demo: <what a person does or sees when this lands>
- Demo step: <the step of the milestone's demo script it makes work, or "none">

## Architecture
- Modules: MOD-03 <name> (test surface: <the interface its tests call>)
- Interfaces: <IF ids it adds or changes>
- Behavior: <SEQ ids and steps, ST ids and transitions>
- Prototype: <PT id and walkthrough, or "no prototype">
- ADRs to respect: <ADR ids>
- Allowed fakes: <the adapters behind the modules' seams, or "none">

## Scope
In: <behaviour and the parts of the system it touches, in prose>
Out: <what is not part of it: later slices by name, and harness lines that go in the harness PR>

## Acceptance criteria
### AC-01: <one line>
Given <state>
When <action>
Then <one measurable outcome>
Seam: <the module's test surface it calls> (draft)
```

Rules for each part:
- **Fresh session.** Every section reads on its own for a session that never saw the PRD, the design or the plan: name the behaviour, cite the ids, and use the glossary's terms.
- **Demo line.** One line, in what a person does or sees ("open the desk screen, lend a book, see its due date"), never a layer ("add the loans table"); it is the slice row's Delivers, made concrete.
- **Acceptance criteria**: Gherkin, tagged `AC-01`, `AC-02` … in order, each with exactly one `Then` and one measurable outcome (status, body, values, stored state).
  Draw them from the flows, transitions and walkthroughs the slice cites: the SEQ's normal and exceptional flows, each ST transition including the refusals, each PT walkthrough line, and the demo step.
  Together they cover the happy path, at least one error and at least one edge case.
  A ticket that touches auth, isolation, personal data or a critical path gets a **security invariant** AC.
- **Every AC can fail.** For each AC, name what you would observe if it were false, and confirm it is false on the code as it is today.
  Replace any AC that is already true today, that only another ticket's work can make true, or that repeats the request instead of an outcome.
- **"Author looks" slices.** When the slice row's Proof is "author looks", the AC's `Then` names what the author sees on the screen or device, and the ticket carries the `hitl` label.
- **Seam lines** are drafts from the module's test surface; `/ticket-normalize` refines them and adds the proof lines before approval.
- **Scope is prose.** Write behaviour and module names; file paths and code go stale by pickup, and `allowed_paths` is written at `/ticket-normalize` against the code as it is then.
  The one exception is a short snippet a prototype produced that states a decision better than prose (a state machine, a schema, a type): inline its decision-rich lines and say it came from the PT id.

With another tracker, write the same content into the issue body (the front-matter fields as a table at the top), and create the issues in the order of the Slices table, so each blocker already exists.
Set dependencies with the tracker's own blocking link where it has one (on GitHub, `gh issue create --blocked-by <numbers>`), and as body text only where it has none.
The harness finds an issue by the number in the ticket id, so create each issue first and give its ticket the issue's number (`SM-23` for issue #23).

Done when every slice row of the current milestone has its ticket, and no other ticket was written.

## Step 4: validate

```bash
python3 .harness/bin/h ticket validate <dir or file>…
```
It checks every ticket against the schema above: required fields, enums, `traces_to` ids, AC numbering, one `Then` per AC, an `area` that exists in the config, dependencies that resolve.
Fix every error it reports and run it again.

Done when `h ticket validate` exits 0 for the whole batch.

## Step 5: check the batch

Check the batch against this list and fix any ticket that misses one:
- every slice row has exactly one ticket, with the slice name in its title;
- every ticket has a demo line that names something a person does or sees, or is a prefactoring or expand-contract ticket;
- the first ticket in order has no dependencies;
- prefactoring and the run kit come before the slices that need them;
- every AC fails on today's code;
- no ticket body holds a file path or code, except a prototype snippet;
- no ticket edits a harness path.

Done when every item holds for every ticket.

## Handoff

Tell the author, in the conversation:
- the ticket of each slice, one line each: `<slice name> - <ticket id> - blocked by: <ticket ids or "none">`;
- the For the harness lines in the README go in a harness PR that merges before the first ticket PR;
- the next step is `/ticket-load` and `/ticket-normalize`, where the author approves the milestone's acceptance criteria as one batch before the first slice starts;
- the build then runs one ticket per session, starting from the README's Frontier;
- follow-ups found while building go to the milestone's Parking list, not into new tickets.
