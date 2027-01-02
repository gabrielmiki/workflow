---
view: quality
status: approved
date: 2026-12-15
vision: VISION.md
---

# Quality scenarios: ledgerlint

Measurable quality scenarios for ledgerlint, each with a source, stimulus, environment, response and measure; evidence in research.md.

## Cards

### QS1 Speed

- *Source*: Finance analyst (A1)
- *Stimulus*: Runs a check on an extract of up to 10M rows
- *Environment*: Normal use on an analyst laptop (N1)
- *Response*: Summary printed and report written
- *Measure*: Under 1 minute for 10M rows
- *Traces*: S1; author; research R4; 03-runtime R2, R4

### QS2 Ledger data stays local

- *Source*: Any run
- *Stimulus*: ledgerlint reads, checks and reports
- *Environment*: Any network state, including none
- *Response*: No ledger data leaves the laptop
- *Measure*: Zero network connections during a run
- *Traces*: C2, P2; 04-deployment N1

### QS3 Every flag explained

- *Source*: Finance analyst (A1)
- *Stimulus*: Opens the report
- *Environment*: After any run
- *Response*: Each flag names its rule, row number and offending values
- *Measure*: 100% of flags
- *Traces*: P3; 03-runtime R5

### QS4 Mapping errors caught early

- *Source*: Month-end close
- *Stimulus*: Mapping rules run on the extract before sign-off
- *Environment*: Rules copied to the laptop (G16)
- *Response*: Every broken mapping is flagged before sign-off
- *Measure*: Zero mapping errors found after sign-off
- *Traces*: S2; 02-use-cases UC-01

### QS5 Partial problems

- *Source*: An extract or rule with a problem
- *Stimulus*: A column is missing or a rule cannot be used
- *Environment*: Any run
- *Response*: The other rules still run; the summary and report list what was skipped
- *Measure*: The run never stops for one bad rule or column
- *Traces*: 02-use-cases UC-01, UC-02; author (G8)

### QS6 Setup without admin rights

- *Source*: Finance analyst (A1)
- *Stimulus*: Sets ledgerlint up on a new laptop
- *Environment*: Windows or macOS, no admin rights; ledgerlint brings its own runtime
- *Response*: ledgerlint runs
- *Measure*: Under 15 minutes, without admin rights, on Windows and macOS
- *Traces*: C1; author; research R6, R8; 04-deployment N1

### QS7 Memory

- *Source*: Finance analyst (A1)
- *Stimulus*: Runs a check on an extract of 10M rows
- *Environment*: Laptop with 8 GB RAM and other apps open
- *Response*: The run finishes without running out of memory
- *Measure*: Peak memory under 1 GB (R2, R4)
- *Traces*: C1; 03-runtime R2, R4; research R2, R4

## Why it looks this way

- One scenario per vision success item (S1, S2) and per measurable constraint (C1, C2), plus P3 and the skipped-rule behaviour the use cases settled.

## Vision changes this needs

- C1 says laptops run Python 3.11 with no admin rights; on macOS the official Python installer needs admin (R6), and 3.11 gets no new installers and reaches end of life around October 2027 (R7). Proposed C1: 'runs on analyst laptops with no admin rights; ledgerlint brings its own runtime'.
- S1 names 1M rows in under a minute; the sketch now targets 10M rows (author). Proposed S1: 'every rule violation with its row number in under a minute for 10M rows'.

## Open for the PRD

- Who writes rules, and whether that needs Python (Q1).
- Running only some rules was dropped for now.
- How R2 and R4 reach 1M rows in under a minute is a design question.
- How ledgerlint is installed without admin rights (C1).
- Report path when findings exceed a spreadsheet's 1,048,576 rows (R1).
- Which per-user installer brings ledgerlint and its runtime to the laptop (QS6; research R8).
