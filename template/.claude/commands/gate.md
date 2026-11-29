---
description: "Steps 9–10 (G2): the review agents whose triggers match the diff, then the full local gate"
argument-hint: "<ticket-id>"
---

**Arguments:** `$ARGUMENTS`. The first word is the ticket id, written `<ID>` below.

Heavyweight gate for **<ID>**.

`python3 .harness/bin/h state set-phase <ID> --phase g2`

## Step 9: Review agents
The agents cannot fetch anything; hand each one what it needs. Capture the diff and the changed
files: `git diff origin/<default_branch>...HEAD`. Every agent also gets the ticket's
`allowed_paths` and reads `.harness/checklists/review-focus.md`.

Run the agents whose trigger matches:

| Agent | Runs when | Also hand it |
|---|---|---|
| **tdd-reviewer** (`final` mode) | always | the ACs. It must answer the deletion question (its final-mode item 5): would deleting the implementation make a test fail? |
| **architecture-reviewer** | the diff is structural (new modules, schemas, routing, settings, infrastructure, anything an ADR governs) | the dependency map and the relevant ADR ids |
| **security-reviewer** | the diff touches auth, crypto, tenancy, personal data, secrets or infrastructure, or the ticket carries a security label | the output of `python3 .harness/bin/h gate security <ID>` and the list of sensitive fields touched. Without the scanner output it correctly answers BLOCKED |

Each verdict is filed by the SubagentStop hook. Then require every agent you ran:

```bash
python3 .harness/bin/h verdict require <ID> tdd-reviewer [architecture-reviewer] [security-reviewer] --phase g2
```

Summarise each verdict. Fix every blocking finding and re-run that agent.

Done when: `verdict require` exits 0 and no blocking finding is open.

## Step 10: Full local gate
```bash
python3 .harness/bin/h gate full <ID>
```
It runs `[gates] full`, the same gate CI runs, and records `G2` in the ticket state. It refuses to
run (exit 2) while G0, G0-scope or G0b is missing, red or older than the last production commit,
and names the gate to run first: cheapest first. On a failure,
read the lines it names (rule id, test id, `file:line`) and fix the cause. A suppression comment is
never the primary fix.

Done when: `h gate full` exits 0.
