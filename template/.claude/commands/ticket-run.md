---
description: "The autonomous per-ticket cycle: from an approved ticket to an open PR through the gates, then the cross-family review and its one correction batch. Stops before the merge; never merges."
argument-hint: "<ticket-id>"
---

**Arguments:** `$ARGUMENTS`. The first word is the ticket id, written `<ID>` below.

Run the full cycle for **<ID>**, from the ticket to an open PR.

You are the driver. The other commands keep their contracts: you sequence them, keep the counters
and decide when the loop is finished. Invoke them; do not re-implement them. Only the stop
condition in §4 ends the loop successfully.

Report evidence, not assertions: the command you ran, its exit code and the lines that matter, the
agent's verdict. "Done" on its own is never a status.

## 0. Preflight
```bash
python3 .harness/bin/h preflight
```
Stop if it fails, and report what failed. A run on a broken environment produces green-looking
results over nothing verified: with the test database down, unit tests pass and every
integration test errors.

Done when: `PREFLIGHT OK`.

## 1. Load and normalize
Run `/ticket-load <ID>`, then `/ticket-normalize <ID>`. Their pauses stand under this driver: the
ask-once dependency gate and the AC/scope approval stop the run and ask. Autonomy covers
implementation, not outward-facing decisions.

Check that the guard is armed before any code:
```bash
python3 .harness/bin/h state show <ID>
```
`status` must be `in_progress`, with non-empty `allowed_paths` and `acceptance_criteria`. Anything
else means the guard is inert and the run has no scope: a hard stop.

Record each phase with `h state set-phase` as you go; the commands do it at their start.

## 2. RED and GREEN (`tdd` areas)
A `verify-only` area skips this section; its G0 runs the area's `verify` commands.

The order depends on `[ac] red`:
- `"all"` (default): `/ac-red <ID>` for every AC, then `/ac-green <ID> AC-NN` for each AC in order;
- `"per-ac"` (pilot): for each AC in order, `/ac-red <ID> AC-NN`, then `/ac-green <ID> AC-NN`.

Under this driver `/ac-green` continues to the next AC instead of stopping.

**Caps.** Each red attempt on an AC is bumped and signalled (`/ac-green` Step 7). At
`[caps] ac_iterations`, abort (§6).

**Guard refusals.** Read the message. If the AC truly needs the path, run the `h state amend` it
gives, with a real reason. If not, it was scope drift: change the code. The budget is
`[caps] amendments` per run, counted per **break**: when several files need widening for one cause,
give each `amend` the same `--break <id>` so they share one slot.

## 3. Gates, cheapest first
Each gate must pass before the next one starts. Fix and re-run a red gate; never go on past it.

### G0: AC traceability (seconds)
```bash
python3 .harness/bin/h trace <ID>
```
Exit 0 is required. It fails on an AC with no tagged test (`untested`), a tag for an AC the ticket
never declared (`undeclared`), red AC tests, or no tests collected. A `verify-only` area runs its
`verify` commands here instead.

### G0-scope: the branch stays in scope (seconds)
```bash
python3 .harness/bin/h scopecheck <ID>
```
Exit 0 is required. Each violation is a `scope_escape` signal: a file changed outside scope,
usually through a shell write. Revert it, or amend with the reason.

### G0b: other tests of every touched area (minutes)
G0 runs only this ticket's tests, so it cannot see a break in another ticket's tests. G0b runs the
unfiltered tests of every touched area plus `[gates] area_always`:
```bash
python3 .harness/bin/h gate g0b <ID>
```
Exit 0 is required. A failure in a file outside `allowed_paths` is a scope question to settle now,
with `amend --break` and the cause named. A `verify-only` area skips G0b.

### G1: runtime evaluation
`python3 .harness/bin/h state set-phase <ID> --phase g1`

If `[runtime]` is not configured, write `G1: N/A (not configured)` in the handoff and go on. N/A is
never a pass, and `runtime.required = true` makes it a stop.

Otherwise, invoke **runtime-evaluator** with the ticket id, the full Gherkin of every AC and
`git diff --name-only origin/<default_branch>...HEAD`. It drives the running app only through
`[runtime] probe`. Then:
```bash
python3 .harness/bin/h verdict require <ID> runtime-evaluator --phase g1
python3 .harness/bin/h signal emit --type evaluator_verdict --ticket <ID> --phase g1 --detail-json '<the verdict JSON>'
```
For every `major` or `critical` finding while G0 was green (the tests passed, the running app was
wrong), also record the escape, the most valuable record the harness produces:
```bash
python3 .harness/bin/h signal emit --type test_escape --ticket <ID> --phase g1 \
  --kv ac=AC-NN --kv finding='<one line>' --kv probe='<the probe that caught it>'
```
- `PASS`: go on.
- `CHANGES_REQUIRED`: fix, re-run G0 then G1, and `h state bump <ID> --counter eval_iterations`. At
  `[caps] eval_iterations`, abort.
- `BLOCKED`: give it what it says is missing. If it cannot reach the app, that is a preflight
  failure.

If you disagree with a finding, prove it with your own probe and put both in the handoff.

### G2: review agents and the full gate
Run `/gate <ID>`. On any failure, record it before fixing:
```bash
python3 .harness/bin/h signal emit --type gate_failure --ticket <ID> --phase g2 \
  --kv check=<check> --kv detail='<one line>'
```

## 4. Stop condition
The PR opens only when **G0 ∧ G0-scope ∧ G0b ∧ G1 ∧ G2** all passed (G1 may be `N/A (not
configured)` only where the config allows it).

## 5. Success: open the PR, then the review
Run `/ticket-close <ID>`. The PR body is evidence, not narrative:
- **What was built**: one paragraph.
- **Delivered, by AC**: one line per `AC-NN`.
- **Interfaces**: functions, endpoints, commands, migrations, schemas added or changed.
- **Evidence**: the G0 AC → test table, the tail of the full gate, the evaluator's probes and
  per-AC results (or `G1: N/A (not configured)`).
- **Merge danger**: is the change a one-way door (data migration, published API, deleted data) or
  a two-way door (revert the commit)? Its blast radius: who or what breaks if it is wrong.
- **Scope amendments**: each one with its reason, or "none".
- **Signals**: `python3 .harness/bin/h signal tail -n 20`.

The ticket file, the handoff and `work/signals/` stay off the feature branch; they ship in the chore PR after the
merge.

Then, in the same run, `/ticket-pr-review <ID>`: the cross-family review and one correction batch.
The run ends when it stops for the human. Never merge, never enable auto-merge, never set `done`.
A blocked review (exit 3) is a stop with its reason, not a retry. Exit 4 (a finding needs the
human) stops and asks.

## 6. Abort: loudly, with the resume command
On a cap, a failed preflight or anything you cannot resolve:
```bash
python3 .harness/bin/h state set-status <ID> --status aborted \
  --reason '<phase>: <what happened>: <what a human needs to decide>'
```
Update the handoff (continuation skill) with the current state and next steps, and print the exact
command that resumes the run. Say plainly which ACs are verified, which are not, and why the run
stopped. Never retry past a cap, never downgrade a gate, never report partial work as success.
