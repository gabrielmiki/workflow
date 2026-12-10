---
name: ticket-generator
description: >
  Use when a PRD is complete (it has an FR/NFR register) and the user asks for tickets, stories or a
  work plan. Turns it into vertical, dependency-ordered, traceable tickets, validated by
  `h ticket validate`. It never invents a requirement; a gap becomes a visible ASSUMPTION.
---

# Ticket generator

Turn a **complete** PRD into tickets an agent can pick up cold and build test-first. Each ticket
traces to requirement ids and carries measurable Gherkin acceptance criteria. This closes the
chain `FR/NFR → ticket → AC → test tagged @ac(<ID>:AC-NN)`.

Write the tickets in `[project] language` from `.harness/config.toml`; field names stay in English.

## Gate: only from a complete PRD
The PRD must have a requirements register (`FR-NN` / `NFR-NN`). If it has none, or the part you
are decomposing has no requirement to trace to, report the gap and stop. Never backfill a
requirement. A missing detail with an obvious boundary becomes an `ASSUMPTION: <…>` line on the
ticket: a prompt for the reviewer, not a fact.

## Phase 1: reason in prose first
Before any structure, think in plain prose about:
- **Vertical slices.** Each ticket is a **tracer bullet**: one narrow path through every layer it
  needs (storage, logic, interface), which can be run and shown on its own. A runnable slice is
  also what the runtime evaluator needs to probe. A ticket that builds one layer for later
  tickets has nothing to verify.
- **Prefactoring first.** If a slice needs the code reshaped, the reshape is its own earlier
  ticket, with no behaviour change.
- **Expand–contract for breaking changes.** A change that breaks consumers (a renamed field, a
  replaced model, a new required setting) becomes three steps: add the new form beside the old,
  move the callers over in batches, then delete the old form. Every step leaves the suite green.
- **Size.** One ticket fits one fresh session's context, and about 200 lines of implementation at
  most. Split anything larger.
- **Dependencies**: what must exist before what.

Done when: you have a list of slices with their order and the reason for each boundary.

## Phase 2: write the tickets
Order them by dependency: blockers before the tickets they block, prefactoring before the slices
that need it.

With a local tracker (`[tracker] kind = "local"`), each ticket is one file, `<dir>/<ID>.md`, with
TOML front-matter between `+++` lines:

```markdown
+++
id           = "ACME-12"
title        = "Create a check-in and read it back"
type         = "story"                  # story | task | bug
area         = "api"                    # an [areas.<name>] from config.toml
traces_to    = ["FR-12", "NFR-04"]      # FR- / NFR- / UC- ids; at least one
complexity   = "medium"                 # simple | medium | complex
dependencies = ["ACME-10"]              # blocking ticket ids
labels       = ["security"]             # brings in the matching reviewers
assumptions  = ["ASSUMPTION: the note field is optional"]
+++

## Description
What it builds and why, tied to the FR ids.

## Scope
In: <behaviour and the parts of the system it touches, in prose>
Out: <what is explicitly not part of it>

## Acceptance criteria
### AC-01: <one line>
Given <state>
When <action>
Then <one measurable outcome>
```

Rules for each part:
- **Acceptance criteria**: Gherkin, tagged `AC-01`, `AC-02` … in order. Each has exactly one `Then`
  with one measurable outcome (status, body, values, stored state). Together they cover the happy
  path, at least one error and at least one edge case. A ticket that touches auth, isolation,
  personal data or a critical path gets a **security invariant** AC. These are drafts:
  `/ticket-normalize` refines them and adds the seams before approval.
- **Scope is prose.** `allowed_paths` globs are written later, at `/ticket-normalize`, against the
  code as it is then. Paths written now would be stale by pickup.
- **traces_to** names at least one PRD id. No id means the ticket is out of scope: drop it or
  report the PRD gap.

With another tracker, write the same content into the issue body (the front-matter fields as a
table at the top), and create the issues **in dependency order**, so each `dependencies` entry
refers to an issue that already exists.

## Phase 3: validate
```bash
python3 .harness/bin/h ticket validate <dir or file>…
```
It checks every ticket against the schema above: required fields, enums, `traces_to` ids,
AC numbering, one `Then` per AC, an `area` that exists in the config, dependencies that resolve.
Fix every error it reports and run it again.

Done when: `h ticket validate` exits 0 for the whole batch.

## Handoff
The tickets go to the spec review: `/ticket-load` and `/ticket-normalize`, one ticket per session,
in dependency order.
