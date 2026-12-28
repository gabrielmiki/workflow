---
scope: product | feature
status: draft | approved
date: YYYY-MM-DD
vision: <path to VISION.md or docs/feature_vision/<slug>.md>
sketch: <docs/sketch/, or none>
research: <docs/prd/research.md, or none>
---

# PRD: <name>

<One or two sentences: what this PRD covers, citing the vision's purpose.>

## Goals and non-goals

- Goals: <cite vision S and P IDs; add only what the interview narrowed>
- Non-goals: <cite vision NG IDs; add the ones the interview found> (mandatory)

## Requirements

| ID | Requirement | Source |
|---|---|---|
| FR-001 | <one testable sentence, in glossary terms> | <UC-01, P2, author, research R1> |
| NFR-001 | <one testable sentence, with its number> | <QS1, C2> |

## User stories

### <role, as the glossary names it> (A1)

- As a <role>, I want <goal>, so that <benefit>. (UC-01; FR-001, FR-002)

## Data

<What is stored, its sensitivity class, isolation, protection at rest, retention.>

## Compliance and safety

<The obligations that apply, each as a label for ticket-generator; the fields that must never be logged. "None" when none apply.>

## Edge cases and error states

- <the case, how it surfaces, the FR that covers it>

## Alternatives considered

- <what was rejected, and why>

<Project sections required by .harness/checklists/elicitation.md, when it exists.>

## Vision changes this needs

- <proposed new wording, per vision or sketch line; "none" when there are none>

## Open for architecture

- <design questions raised in the interview: structure, technology, test seams>

## Open questions

- <questions the author left open, and what each blocks>
