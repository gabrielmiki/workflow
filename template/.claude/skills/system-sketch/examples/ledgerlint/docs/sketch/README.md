---
status: approved
date: 2026-12-15
vision: VISION.md (status: draft)
---

# System sketch: ledgerlint

A high-level draft of the system, made before the PRD.
Each view shows the system from one angle; IDs are shared across views.
Built on a draft VISION.md: the vision changes below go back to `/project-vision` before the PRD.

## Views

| File | Shows | Status |
|---|---|---|
| [01-context.md](01-context.md) | ledgerlint as one box, the analyst, and the files and systems around it | approved |
| [02-use-cases.md](02-use-cases.md) | what the analyst does with ledgerlint: UML use case diagram and descriptions | approved |
| [03-runtime.md](03-runtime.md) | the five runtime parts and the data between them | approved |
| [04-deployment.md](04-deployment.md) | where each part and file lives: one laptop, rules copied from a shared drive | approved |
| [05-quality.md](05-quality.md) | seven measurable quality scenarios | approved |
| [research.md](research.md) | findings R1-R10 behind the quality measures | - |

## IDs

- `S` the system; `A` people who use it; `X` people who matter but never use it; `E` outside systems and files.
- `UC-` use cases; `R` runtime parts; `N` deployment nodes; `QS` quality scenarios; `R1`-`R10` in research.md are findings.

## Vision changes this needs

- C1: "runs on analyst laptops with no admin rights; ledgerlint brings its own runtime" (research R6, R7).
- S1: every rule violation with its row number in under a minute for 10M rows (author).

## For the PRD

- The actor (A1) becomes the role; use cases UC-01 and UC-02 become user stories and functional requirements.
- Quality scenarios QS1-QS7 become non-functional requirements.
- Open questions:
  - Who writes rules, and whether that needs Python (vision Q1).
  - Running only some rules was dropped for now.
  - How R2 and R4 reach 10M rows in under a minute (streaming engine choice) is a design question.
  - Which per-user installer brings ledgerlint and its runtime to the laptop (research R8).
  - Report path when findings exceed a spreadsheet's 1,048,576 rows (research R1).
