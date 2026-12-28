---
status: draft
date: YYYY-MM-DD
prd: <path to the PRD>
sketch: docs/sketch/
vision: <path to VISION.md>
depth: <full | light>
---

# Architecture: <project>

<One sentence: what this package is and who reads it.>

## Destination

<One line: what the approved package lets the tickets do.>

## How to read it

- Start here, then open only the files your ticket names.
- `behavior/` holds sequences (SEQ) and state machines (ST); `prototypes.md` holds prototype verdicts (PT).
- `views/` holds the C&C, module and allocation views; `modules/` holds one file per module, the file a ticket session reads.
- `mapping.md` relates components, modules, nodes and requirements.
- Every view has a primary diagram with a key, an element catalog, and rationale.
- A module is a unit of code with an interface (module view); a component is a unit at run time (C&C view); an area is the harness's `[areas.*]` grouping of modules that one loop builds.

## IDs

| Prefix | Element | File |
|---|---|---|
| DRV | driver | this README |
| SEQ | sequence | `behavior/` |
| ST | state machine | `behavior/` |
| PT | prototype | `prototypes.md` |
| CMP, CON | component, connector | `views/cc.md` |
| MOD | module | `views/modules.md`, `modules/` |
| IF | interface | `modules/` |
| N | node, kept from the sketch | `views/allocation.md` |
| D | decision | this README |
| F | research finding | `research.md` |
| NNNN | ADR | `adr-proposed/`, then `docs/adr/` |

## Drivers

| ID | Driver | Rank | Source |
|---|---|---|---|
| DRV1 | <use case, quality scenario, NFR or constraint> | 1 | <UC, QS, NFR, C ids> |

## Files

| File | Shows | Status |
|---|---|---|
| <path> | <one line> | <approved YYYY-MM-DD> |

## Decisions so far

- D1 - <what was chosen, over what> - <file or ADR that shows it>

## Not yet specified

- <open item> - resolves by <G question | research | prototype | task>

## Out of scope

- <what this package does not design> - <why>

## Upstream changes this needs

- <vision, sketch or PRD line, and the proposed new wording; "none" when there are none>

## For the harness

- AGENTS.md: <architecture pointer line; one WHY line per ADR that changes how code is written>
- .harness/config.toml: <[areas.*] paths, [runtime] up and probe, dependency lint in [gates]>
- .harness/checklists/review-focus.md: <one invariant per line, each citing its ADR or QS>

## For ticket-generator

- Slices follow SEQ paths: one flow, or one exceptional flow, per ticket.
- Each ticket names its MOD and IF ids, its test surface (the `Seam:` line), its ST and PT ids, and its ADRs.
- `area` comes from the allocation view's work assignment table.
