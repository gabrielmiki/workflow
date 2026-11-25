---
description: "Steps 1–5: Gherkin ACs, allowed_paths and the scope sweep, test-plan review of the draft, human approval, arm the guard, impact analysis, an AC-ordered plan, and the handoff"
argument-hint: "<ticket-id>"
---

**Arguments:** `$ARGUMENTS`. The first word is the ticket id, written `<ID>` below.

Spec gate for **<ID>**. Steps run in order, except Step 2, which runs inside Step 1c. The only pause
is the approval in Step 1c.

## Step 1: Acceptance criteria and scope

### 1a. Acceptance criteria
Refine the ticket's draft **Gherkin** acceptance criteria (or write them if it has none), each
tagged `AC-NN`:
- one measurable outcome per AC;
- together they cover the happy path, at least one error and at least one edge case;
- a **security invariant** AC for any auth, tenancy, personal-data or other sensitive surface. It
  carries an Examples table with **one row per entry point** that can reach the protected state
  (every login route, token refresh, each layer of enforcement tested with the others bypassed),
  and its Then-steps cover **every observable channel**: status, body, headers, counters, records
  written to other subsystems. A rule that holds on the route the AC named often fails on another
  route or channel;
- one **seam line** per AC: the public interface its test will call (`Seam: <function, endpoint,
  command>`). It is approved together with the AC, so RED never waits for a question.

**Bug tickets** (type or label `bug`) get the diagnosis first, and the ACs come from it:
1. a command that reproduces the bug, run and shown failing;
2. the smallest input that still fails;
3. three to five hypotheses, each with the observation that would rule it out, then tested;
4. AC-01 is the regression test for the confirmed cause, and it must fail before the fix.

### 1b. allowed_paths and the scope sweep
Write `allowed_paths` as concrete globs derived from the ticket's scope.

Then sweep for files the change will reach that the scope does not name:
- for every component, type or resource the ticket creates or adds children to, grep the tests
  for its name and for placeholder or count pins. Earlier tickets' pins break by design when a
  later ticket adds to them;
- when the ticket **changes a contract** (swaps a model, removes or renames a field, adds a
  required setting or env var, puts a check in front of existing entry points), grep for its
  consumers: constructor and keyword shapes, commands that build it, tests that pin required
  settings, shared fixtures, scripts that coverage never reaches;
- grep every **new public identifier** the plan introduces across the tests: name-based static
  checks match spelling, not imports;
- run every item of `.harness/checklists/scope-sweep.md` and record a result per id:
  `S-NN: hit → <file> (<reason>)` or `S-NN: no hit`.

Add each hit to `allowed_paths` with a one-line reason, or record it as a follow-up. Declare
only what the change needs; a path you merely expect the guard to block is handled later by
`h state amend`, with its reason.

### 1c. Review the draft, then approval
**Before you ask anything**, so the human is asked once and not twice:
1. Create a **DRAFT** handoff skeleton with the **continuation** skill at
   `work/handoffs/<area>/<ID>-<slug>.md`, its title line marked `DRAFT — not yet approved`, so every
   later step appends to one file.
2. Register the draft. It files reviewer verdicts without arming the guard:
   ```bash
   python3 .harness/bin/h state draft <ID> --area <area> --handoff work/handoffs/<area>/<ID>-<slug>.md
   ```
3. Run **Step 2** (tdd-reviewer, `plan` mode) now, on the draft ACs, and fold every finding into the
   draft wording.

Then ask the human once, showing the ACs with their seam lines, `allowed_paths` with reasons, the
sweep results, and the tdd-reviewer verdict with what you changed because of it. Change nothing
outside the conversation until the answer. Record the pause before asking,
`python3 .harness/bin/h signal emit --type human_pause --ticket <ID> --kv class=ac_approval
--kv question='Approve <n> ACs and <m> allowed_paths?'`, and resolve it with the answer
(`h signal resolve --ref <pause id> --as '<approved | the changes asked>'`). A re-ask after a
rejection is a new pause.

On approval:
1. Write the approved ACs and `allowed_paths` into the ticket's working copy,
   `<[tracker] dir>/<ID>.md` (`allowed_paths` goes in its front-matter), then run
   `python3 .harness/bin/h ticket sync <ID>`. It validates the file and mirrors it to the tracker
   (for `linear-mcp` it prints the block to post through the MCP). Ticket state is the source of
   truth; the tracker is a copy.
2. Drop the `DRAFT` marker from the handoff's title line.
3. Arm the guard:
   ```bash
   python3 .harness/bin/h state init <ID> --area <area> \
     --allowed-path '<glob>' [--allowed-path '<glob>' …] \
     --ac AC-01 [--ac AC-02 …] --handoff work/handoffs/<area>/<ID>-<slug>.md
   ```
   It refuses a non-glob entry and any glob that reaches a foundation path. It keeps the draft's
   verdicts, so Step 2's `verdict require` still passes.

If the human asks for changes, revise the draft and ask again; nothing is armed until approval. If
they reject it outright, delete the DRAFT skeleton and run `h state release <ID>`.

Done when: `h state show <ID>` reports `in_progress` with the approved paths and ACs.

## Step 2: Validate the test plan (tdd-reviewer)
This step runs **inside Step 1c, before the approval question**, on the draft ACs and after the
draft is registered. Its contract is kept here, in one place.

Invoke **tdd-reviewer** in `plan` mode with the full ticket text, the ACs with their seam lines,
and the sweep results. The SubagentStop hook files its verdict. Then:

```bash
python3 .harness/bin/h verdict require <ID> tdd-reviewer --phase normalize
```

Fix every `NEEDS_REVISION` finding in the draft wording before asking for approval. Re-run it only
if a fix, or a change the human asked for, changed an AC's meaning.

Done when: `verdict require` exits 0 and no finding is open.

## Step 3: Impact analysis
Write the `## Impact Analysis` section of the handoff: the modules and files touched, the riskiest
points, and the blast radius across areas.

Now that you are reading the code, re-check for dependencies the ticket did not declare. Add each
one to the manifest with its kind and action (same table as `/ticket-load`). A new
`dep PR first`, `stub + track` or `human-confirm infra` row re-opens the ask-once gate.

Done when: the section is written and the manifest is complete.

## Step 4: Plan, ordered by AC
`python3 .harness/bin/h state set-phase <ID> --phase plan`

Write the plan AC by AC (AC-01 first): the production change and the test that proves it, at the
approved seam. Every file must be inside `allowed_paths`; a file outside it is a scope question to
settle now, before any code.

If the plan is **structural** (new modules, schemas, routing, settings, infrastructure, or anything
an ADR governs), invoke **architecture-reviewer** with the plan, the dependency map and the relevant
ADR ids, then:

```bash
python3 .harness/bin/h verdict require <ID> architecture-reviewer --phase plan
```

Resolve every `REVISE` or `BLOCK` finding before code.

Done when: the plan covers every AC and every review verdict is resolved.

## Step 5: The handoff
Use the **continuation** skill to fill the handoff with what Steps 0–4 established. The
`## Post-mortem` section stays a TODO until `/ticket-close`.

Foundation paths (`[paths] foundation`) are denied to write tools in every session; changes to
them go through their own reviewed PR. Stop after Step 5.
