---
view: <cc | modules | allocation>
status: approved
date: YYYY-MM-DD
prd: <path to the PRD>
---

# <View name>: <project>

<One sentence: what this view shows and which readers use it.>

## Primary presentation

```mermaid
<the approved Mermaid source>
```

Key: <what each box, line and arrow means; whether every element in scope is shown, and what `...` stands for>

## Element catalog

| ID | Element | Responsibility | Properties | Source |
|---|---|---|---|---|
| <ID> | <name> | <one to three duties> | <owned data and sensitivity, style, guarantee, paths> | <DRV, FR, NFR, UC, QS, SEQ, R, or "author"> |

<View-specific tables from views.md: connectors, uses table, data model, implementation, work assignment, run and probe.>

## Context

<What lies outside this view's scope and how it connects, in this view's vocabulary: outside systems, actors, other views' elements.>

## Behavior

- <SEQ and ST ids that show how these elements act together>

## Rationale

- <why it looks this way, citing drivers, findings and ADRs>
- <options considered and rejected, and why>

## Upstream changes this needs

- <"none" when there are none>

## Open

- <item, and how it resolves; "none" when there are none>
