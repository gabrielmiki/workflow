---
id: MOD-NN
title: <module name>
status: approved
date: YYYY-MM-DD
area: <harness area>
---

# MOD-NN <module name>

## Responsibility

- <one to three duties, in glossary terms>

## Owns

- Data: <entities and their sensitivity, or "none">
- State machines: <ST ids, or "none">
- Implements components: <CMP ids>

## Interfaces it provides

| ID | Operation | Inputs | Outputs | Errors | Kind |
|---|---|---|---|---|---|
| IF-NN | <name> | <...> | <...> | <...> | <test surface, adapter to E1, or internal> |

## Interfaces it requires

- <IF ids of other modules, or outside systems through which adapter>

## Dependency category

<in-process | local stand-in | owned remote | true external>

## Tests

- Test surface: <IF ids its tests call; fills each ticket's `Seam:` line>
- Seams: <IF id, the adapter that fills it in production and the one in tests; or "none">

## Paths

- Code: <glob>
- Tests: <glob>

## Constraints

- ADRs: <NNNN ids>
- Invariants: <what a reviewer checks>

## Serves

- <FR, NFR, UC, QS ids>
- Behavior: <SEQ and PT ids>

## Open

- <item, and how it resolves; "none" when there are none>
