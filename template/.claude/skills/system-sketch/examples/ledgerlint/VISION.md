---
scope: product
parent: none
ticket: none
owner: mgabriel
status: draft
date: 2026-12-01
research: [docs/research/vision/stage_1.md]
---

# Vision: ledgerlint

ledgerlint exists so that finance analysts can trust a ledger extract before they build on it.

## Users and problem

Finance analysts who reconcile general-ledger extracts in spreadsheets each month-end.
Today they find broken mappings and duplicate journal lines by eye, which is slow, and they find them late, which is after the numbers have already been sent on to the controllers.

## Success looks like

- S1 An analyst runs one command on an extract and gets every rule violation with its row number in under a minute for 1M rows.
- S2 Analysts stop finding mapping errors after month-end sign-off.

## Principles

Ranked: a higher principle wins a conflict with a lower one.

- P1 **Read-only** - ledgerlint never writes to a source system; it reads extracts and reports.
- P2 **Local-first** - Every check runs on the analyst's machine without a network connection.
- P3 **Explain every flag** - Each violation names the rule and the row; no unexplained scores.

## Non-goals

- NG1 It is not a dashboard or hosted service.
- NG2 It does not fix data; correcting entries stays with the analyst and the system of record.
- NG3 It does not replace the ERP's own period-close controls.

## Constraints

- C1 Runs on analyst laptops with Python 3.11 and no admin rights.
- C2 Ledger data never leaves the analyst's machine.

## Decision rule

A change aligns when it makes a flag faster, clearer, or more accurate while keeping P1, P2 and C2.
A change should be resisted when it writes to a source system (P1, NG2), needs a server (NG1, P2), or moves ledger data off the machine (C2).

## Open questions

- Q1 **Rule authoring**: Can analysts write their own rules without Python?
  ➡️ Resolve in: PRD interview
