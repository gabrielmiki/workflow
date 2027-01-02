---
status: approved
date: YYYY-MM-DD
vision: <path to VISION.md>
---

# System sketch: <project>

A high-level draft of the system, made before the PRD.
Each view shows the system from one angle; IDs are shared across views.

## Views

| File | Shows | Status |
|---|---|---|
| [01-context.md](01-context.md) | the system as one box, the people around it, and outside systems | approved |
| [02-use-cases.md](02-use-cases.md) | what each person does with the system | approved |
| [03-runtime.md](03-runtime.md) | the main runtime parts and the data between them | approved |
| [04-deployment.md](04-deployment.md) | where each part runs | <approved, or "not needed: no vision item on location"> |
| [05-quality.md](05-quality.md) | measurable quality scenarios | approved |

## IDs

- `S` the system; `A` people who use it; `X` people who matter but never use it; `E` outside systems and files.
- `UC-` use cases; `R` runtime parts; `N` deployment nodes; `QS` quality scenarios.

## Vision changes this needs

- <collected from every view; "none" when there are none>

## For the PRD

- Actors (A) become roles; use cases (UC) become user stories and functional requirements.
- Quality scenarios (QS) become non-functional requirements.
- Open questions:
  - <collected "Open for the PRD" items from every view>
