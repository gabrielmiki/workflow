---
view: context
status: approved
date: 2026-12-15
vision: VISION.md
---

# Context view: ledgerlint

Shows ledgerlint as one box, the people around it, and the files and systems it exchanges data with.

```mermaid
flowchart LR
  A1(["A1 Finance analyst"])
  X1(["X1 Controllers"])
  E1[("E1 ERP - system of record")]
  E2[/"E2 GL extract file (CSV)"/]
  E4[/"E4 Rules folder, incl. mapping rules"/]
  E5[/"E5 Violation report"/]
  subgraph laptop["Analyst laptop - offline"]
    S["ledgerlint"]
  end
  E1 -. "analyst exports, outside ledgerlint" .-> E2
  A1 -- "runs: ledgerlint check" --> S
  E2 -- "read only" --> S
  E4 -- "read only" --> S
  S -- "every flag: rule + row" --> E5
  E5 -- "reads, fixes data in the ERP" --> A1
  A1 -. "sends numbers after sign-off" .-> X1
```

## Elements

| ID | Element | Role | Source |
|---|---|---|---|
| S | ledgerlint | Checks a ledger extract against rules and reports every violation, on the analyst's laptop with no network. | Purpose, P2, C1 |
| A1 | Finance analyst | The only person who runs it; reads the report and fixes data in the system of record. | Users, NG2 |
| X1 | Controllers | Receive the numbers after sign-off; never use ledgerlint. | Problem, author |
| E1 | ERP | Where the ledger lives; ledgerlint never connects to it or writes to it. If unavailable: no effect, ledgerlint works on an exported file. | P1, NG2, NG3 |
| E2 | GL extract file | The input: a month-end CSV export, up to 1M rows. If unreadable: ledgerlint stops and says why. | S1, README |
| E4 | Rules folder | The rules to apply, including the expected account mappings, read from a folder on the laptop. Who writes them is open. If missing: ledgerlint stops and says why; with no mapping rules, the report says mappings were not checked. | README, Q1, author |
| E5 | Violation report | A report file on the laptop with every flag (rule and row number), plus a short summary in the terminal. If it cannot be written: the summary still prints, ledgerlint says why the report failed and exits with an error. | S1, P3, C2, author |

## Why it looks this way

- One box on one laptop, with no server and no network: P2, C2, NG1.
- Every arrow into ledgerlint is read only, and no arrow goes back to the ERP: P1, NG2.
- Fixing data is the analyst's job, outside the system: NG2.

## Vision changes this needs

- none

## Open for the PRD

- Who writes rules, and whether that needs Python (Q1).
