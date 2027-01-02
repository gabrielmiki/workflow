---
view: runtime
status: approved
date: 2026-12-15
vision: VISION.md
---

# Runtime view: ledgerlint

Shows the main parts of a running ledgerlint and the data that moves between them.

```mermaid
flowchart LR
  A1(["A1 Finance analyst"])
  E2[/"E2 GL extract file"/]
  E4[/"E4 Rules folder"/]
  E5[/"E5 Violation report"/]
  subgraph S["ledgerlint"]
    R1["R1 Command line"]
    R2["R2 Extract reader"]
    R3["R3 Rule loader"]
    R4["R4 Rule engine"]
    R5["R5 Report writer"]
  end
  A1 -- "extract and rules paths" --> R1
  R1 -- "extract path" --> R2
  R1 -- "rules path" --> R3
  E2 -- "rows, read only" --> R2
  E4 -- "rule files, read only" --> R3
  R2 -- "rows, missing columns" --> R4
  R3 -- "rules, unusable rules" --> R4
  R4 -- "violations, skipped rules" --> R5
  R5 -- "report file" --> E5
  R5 -- "summary" --> R1
  R1 -- "summary in the terminal" --> A1
```

## Elements

| ID | Element | Role | Source |
|---|---|---|---|
| R1 | Command line | Takes the extract and rules paths, starts the run, prints the summary. Serves UC-01. | README, 02-use-cases UC-01 |
| R2 | Extract reader | Reads the CSV extract row by row and notes missing columns. Holds ledger rows (sensitive) in memory only. Serves UC-01. | 01-context E2, S1, C2 |
| R3 | Rule loader | Reads the rules folder, including mapping rules, and reports rules it cannot use. Serves UC-01, UC-02. | 01-context E4, 02-use-cases UC-02 |
| R4 | Rule engine | Applies every usable rule to every row and collects violations; skips rules whose columns are missing. Serves UC-01; carries S1 (1M rows in under a minute). | S1, P3, 02-use-cases UC-01 |
| R5 | Report writer | Writes the report file next to the extract, with each flagged row's rule, row number and offending values, and builds the summary. Holds ledger values (sensitive) only in that file on the laptop. Serves UC-01. | 01-context E5, P3, C2, author |

## Why it looks this way

- Everything runs inside one process on the laptop, with no network: P2, C2, NG1.
- Only R2 touches the extract and only R3 touches the rules, both read only: P1.
- Every violation carries its rule and row from R4 to R5, so every flag is explained: P3.
- Nothing is kept between runs; the only thing left on disk is the report: C2, author.

## Vision changes this needs

- none

## Open for the PRD

- Who writes rules, and whether that needs Python (Q1).
- Running only some rules was dropped for now.
- How R2 and R4 reach 1M rows in under a minute (streaming, parallel work) is a design question.
