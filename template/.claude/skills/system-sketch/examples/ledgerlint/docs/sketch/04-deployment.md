---
view: deployment
status: approved
date: 2026-12-15
vision: VISION.md
---

# Deployment view: ledgerlint

Shows where each part of ledgerlint runs and where its files live.

```mermaid
flowchart LR
  A1(["A1 Finance analyst"])
  E1[("E1 ERP")]
  N4[("N4 Shared drive - team rules")]
  subgraph N1["N1 Analyst laptop - Windows or macOS, no admin rights"]
    subgraph N2["N2 ledgerlint process, run by the analyst"]
      R1["R1 Command line"]
      R2["R2 Extract reader"]
      R3["R3 Rule loader"]
      R4["R4 Rule engine"]
      R5["R5 Report writer"]
    end
    subgraph N3["N3 Local folders"]
      E2[/"E2 GL extract file"/]
      E4[/"E4 Rules folder"/]
      E5[/"E5 Violation report"/]
    end
  end
  E1 -. "analyst exports, outside ledgerlint" .-> E2
  A1 -- "terminal" --> R1
  E2 -- "local disk read" --> R2
  E4 -- "local disk read" --> R3
  R5 -- "local disk write" --> E5
  N4 -. "analyst copies rules, outside ledgerlint" .-> E4
```

## Elements

| ID | Element | Role | Source |
|---|---|---|---|
| N1 | Analyst laptop | The only machine that runs ledgerlint: Windows or macOS, no admin rights; ledgerlint brings its own runtime. | C1, P2, author |
| N2 | ledgerlint process | One process the analyst starts from the terminal; holds R1-R5 and ends when the report is written. | 03-runtime R1-R5, README |
| N3 | Local folders | Where the extract, the rules copy and the report live, on the laptop's disk. | 01-context E2, E4, E5, C2, author |
| N4 | Shared drive | Network drive holding the team's rules. The analyst copies them to N3 before a run; ledgerlint never reads the drive. | author |

## Why it looks this way

- Every part runs on one laptop; extract and report stay on its disk: P2, C2.
- The shared drive stays outside ledgerlint, like the ERP export: checks still run with no network (P2).
- No arrow reaches the ERP; the export happens outside ledgerlint: P1.
- Installing without admin rights shapes how ledgerlint is packaged: C1, left to the PRD.

## Vision changes this needs

- none

## Open for the PRD

- Who writes rules, and whether that needs Python (Q1).
- Running only some rules was dropped for now.
- How R2 and R4 reach 1M rows in under a minute is a design question.
- How ledgerlint is installed without admin rights (C1).
