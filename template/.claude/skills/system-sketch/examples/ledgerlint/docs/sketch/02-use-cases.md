---
view: use-cases
status: approved
date: 2026-12-15
vision: VISION.md
---

# Use case view: ledgerlint

Shows what the finance analyst does with ledgerlint, as a UML use case diagram plus one description per use case.

![Use case diagram](02-use-cases.svg)

## Elements

| ID | Element | Role | Source |
|---|---|---|---|
| A1 | Finance analyst | Primary actor: runs checks and keeps the rules. | 01-context A1 |
| UC-01 | Check an extract | Find every rule violation in one month-end extract before sign-off. | S1, S2, P3 |
| UC-02 | Maintain rules | Add or change a rule, including expected mappings. | Q1, 01-context E4, author |

## Use case descriptions

### UC-01 Check an extract

- *Description*: Checking one month-end ledger extract against the rules before the numbers are sent on.
- *Primary actors*: Finance analyst (A1)
- *Secondary actors*: none
- *Flow of events*: The use case starts when the analyst runs one command on an exported extract (E2) and the rules folder (E4). ledgerlint reads both, applies every rule to every row, prints a short summary, and writes the violation report (E5) next to the extract. The analyst opens the report and fixes each flagged row in the ERP. The use case ends when the report is written.
- *Exceptional flow of events*: If the extract cannot be read or the rules folder is missing, ledgerlint stops, says why, and writes no report. If there are no mapping rules, the check runs and the report says mappings were not checked. If the extract lacks a column a rule needs, that rule is skipped, and the summary and the report say so.
- *Postconditions*: The extract is unchanged; the report lists every violation with its rule and row (P1, P3).
- *Traces*: S1, S2, P1, P3; 01-context E2, E4, E5

### UC-02 Maintain rules

- *Description*: Adding or changing a rule, including an expected account mapping.
- *Primary actors*: Finance analyst (A1)
- *Secondary actors*: none
- *Flow of events*: The use case starts when the analyst finds a new account, a changed mapping, or an error they keep catching by eye. They add or edit a rule in the rules folder. The next check uses it, and the use case ends.
- *Exceptional flow of events*: If a rule has a mistake, the next check reports which rule could not be used. How rules are written is left to the PRD (Q1).
- *Traces*: Q1; 01-context E4

## Why it looks this way

- One actor, as the context view settled: only the analyst uses ledgerlint.
- UC-01 carries both success items: S1 (speed) and S2 (mapping errors caught before sign-off).
- Files are not actors: the extract, rules and report appear in the descriptions, not as stick figures.

## Vision changes this needs

- none

## Open for the PRD

- Who writes rules, and whether that needs Python (Q1).
- Running only some rules was dropped for now; the PRD can bring it back.
