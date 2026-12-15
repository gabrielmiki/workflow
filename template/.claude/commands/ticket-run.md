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

Run any noisy command that is not an `h` verb (a test runner, a build, a linter) through
`python3 .harness/bin/h quiet --name <label> -- <command>`. It keeps the full log under
`.harness/run/logs/`, prints the exit code, the failure lines and the tail, and returns the
command's own exit code. Never pipe a check into `| tail`: the pipe reports `tail`'s exit code and
hides a red run. The `h` verbs already print this way.

### Every question to the human: record, ask, resolve
Before **every** stop that waits on the human (the dependency go/no-go, the AC approval, a review
finding that needs them, the routing of follow-ups, the merge), record the pause, then ask:
```bash
python3 .harness/bin/h review arbitrate <ID> --class <class> --question-file - <<'Q'
<the question as you will ask it, with its labelled options (A, B, …) and your recommendation>
Q
```
The question cites only evidence a reader of the checkout can open: copy logs and measurements to
`<the handoff's folder>/evidence/<ID>/` first and name those paths (the rule is in
`/ticket-normalize` 1c). A path under `.harness/run/` or a session's scratch folder is not
evidence to the arbiter or the human.
`<class>` is one of `ac_approval`, `technical`, `routing`, `mechanical`, `merge`, `foundation`,
`compliance`, `adr`. It records the `human_pause` and prints its id. With `[review.arbiter]
enabled` it also prints a second opinion from another model (never for `merge`, `foundation`,
`compliance` or `adr`): attach that brief to the question as advice. **The human answers every
question**; never act on the arbiter's answer instead. After the answer:
`python3 .harness/bin/h signal resolve --ref <pause id> --as '<the answer>'`; start it with the
option label the human picked (`A: …`), so a retro can tell how often the arbiter agreed.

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
ask-once dependency gate and the AC/scope approval stop the run and ask. Their closing stop
(`/ticket-load`'s "Stop after the summary", `/ticket-normalize`'s "Stop after Step 5") does not end the run:
go on to the next command. Autonomy covers implementation, not outward-facing decisions.

Check that the guard is armed before any code:
```bash
python3 .harness/bin/h state show <ID>
```
`status` must be `in_progress`, with non-empty `allowed_paths` and `acceptance_criteria`. Anything
else means the guard is inert and the run has no scope: a hard stop.

Record each phase with `h state set-phase` as you go; the commands do it at their start (`normalize`,
`plan`, `red`, `green`, `g1`, `g2`, `close`, `pr-review`). It keeps a timestamped history and a
`phase` signal, and the context hook records the context size at each change, so never skip it.

## 2. RED and GREEN (`tdd` areas)
A `verify-only` area skips this section; its G0 runs the area's `verify` commands.

The order depends on `[ac] red`:
- `"all"` (default): `/ac-red <ID>` for every AC, then `/ac-green <ID> AC-NN` for each AC in order;
- `"per-ac"` (pilot): for each AC in order, `/ac-red <ID> AC-NN`, then `/ac-green <ID> AC-NN`.

Under this driver `/ac-red`'s closing stop does not end the run either: GREEN follows.
Under this driver `/ac-green` continues to the next AC instead of stopping.

**Caps.** `h commit --ac` keeps the per-AC count: each call whose AC tests are red is one attempt
(an `ac_iteration` signal with `cause=test`); a lint, type or secret refusal with green tests is
not. When `h commit` exits `3` (the cap, `[caps] ac_iterations`), abort (§6): the AC was specified
or planned wrong. Never count by hand.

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
usually through a shell write, or an evidence file committed on the branch. Revert it, or amend
with the reason; an evidence file is the human's to take off the branch.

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

Otherwise, first make sure the app it will probe is up and current:
```bash
python3 .harness/bin/h gate prepare <ID>
```
It runs `[runtime] up` and `[runtime] prepare` (a database migrated to this branch, for example).
Exit 0 is required: a probe against a stale app judges the wrong code.

**Every `pin+mutant` AC has its break saved as a diff** before G1, at
`<the handoff's folder>/mutants/<ID>-AC-NN-<name>.diff`. Make the break in the code under test
(never in a test or the harness), `git diff -- <file> > <that path>`, then `git apply -R <that path>`
and confirm `git status` is clean for the file. Prove it yourself first:
`python3 .harness/bin/h mutant <ID> --ac AC-NN --diff <path> --test <test id>` must print
`"result": "killed"`. The evaluator runs the same command; a diff that no longer applies to `HEAD`
(`does_not_apply`) fails the AC, so save it again after any later change to that file.

Then invoke **runtime-evaluator** with the ticket id, the full Gherkin of every AC,
`git diff --name-only origin/<default_branch>...HEAD`, and the **proof routes** exactly as the state
holds them (`proof_routes` and `route_reasons` of `h state show <ID>`, or `proof_routes: none
recorded`). Never hand it a route the state does not hold. It drives the running app only through
`[runtime] probe`, and runs `h mutant` for a `pin+mutant` AC. Then:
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
  failure. If what it needs cannot be provided, the run goes on only by the human's word: ask
  them, with the evaluator's reason, recording the pause while the phase is still `g1`
  (`h review arbitrate <ID> --class technical --question-file -`, "Every question to the human")
  and resolving it with the answer. The audit then lists it as `g1_exception`, and the PR reports
  "G1 BLOCKED: human exception `<pause id>`", never PASS.

A `PASS` counts when every AC is proven by its declared route: `probe` with probe evidence,
`pin+mutant` with the pin passing and a killed mutant, `none` reported as `accepted_gap`. A route
that fails at G1 is a finding to fix, not a reason to change the route: a new route is a new
approval question.

If you disagree with a finding, prove it with your own probe and put both in the handoff.

### G2: review agents and the full gate
Run `/gate <ID>`. `h gate full` records a `gate_failure` for each red command itself; do not emit
one by hand (it would count twice). Fix the cause and re-run.

## 4. Stop condition
The PR opens only when **G0 ∧ G0-scope ∧ G0b ∧ G1 ∧ G2** all passed (G1 may be `N/A (not
configured)` only where the config allows it).

## 5. Success: open the PR, then the review
Run `/ticket-close <ID>`. The PR body is evidence, not narrative:
- **What was built**: one paragraph.
- **Delivered, by AC**: one line per `AC-NN`.
- **Interfaces**: functions, endpoints, commands, migrations, schemas added or changed.
- **Evidence**: the G0 AC → test table (one row per AC, `| AC-NN | `path/to/test_file` |`, the
  files G0 credits; `h audit` compares it with the suite), the tail of the full gate, the evaluator's probes and
  per-AC results with each AC's route (or `G1: N/A (not configured)`). An AC declared `none`
  is written "AC-NN not proven: accepted gap: `<reason>`", never as a pass.
- **Merge danger**: is the change a one-way door (data migration, published API, deleted data) or
  a two-way door (revert the commit)? Its blast radius: who or what breaks if it is wrong.
- **Scope amendments**: each one with its reason, or "none".
- **Signals**: `python3 .harness/bin/h signal tail -n 20`.

The ticket file, the handoff, its `mutants/` diffs and `work/signals/` stay off the feature branch;
they ship in the chore PR after the merge.

Then, in the same run, `/ticket-pr-review <ID>`: the cross-family review and one correction batch.
The run ends when it stops for the human. Never merge, never enable auto-merge, never set `done`.
A blocked review (exit 3) is a stop with its reason, not a retry. Exit 4 (a finding needs the
human) stops and asks.

### Checkpoints: where a compaction is safe
The model cannot run `/compact`; the user does, or autocompact does (`[context] autocompact_pct`,
50% by default). The context hook records every compaction and, afterwards, re-injects the
ticket's phase and the handoff's `Current state` and `Next steps`. So refresh those two sections
(continuation skill) at each checkpoint:

| Checkpoint | Why it is safe |
|---|---|
| **C1**: after the normalize approval, before RED | ACs, plan and scope are on disk; the guard is armed |
| **C2**: between two ACs | each AC is committed by `h commit`; acceptable, not ideal |
| **C3**: G2 green, before `/ticket-close` (the best one) | every gate verdict is in the state and the handoff |
| **C4**: after the merge | prefer a fresh session for `finalize` and the chore PR |

Never inside G1 (the evaluator iteration is not on disk yet), and never between `h review review`
and `dispose` (the judgements are not recorded yet). The hook warns if a compaction lands there.

Under `/fleet` the worker rules (in the system prompt) make C1 and C3 hard stops: refresh the
handoff, `h signal emit --type checkpoint --ticket <ID> --kv name=C1` (or `C3`), and end the
turn. The lead compacts the session and sends `FLEET CONTINUE`. A follow-up that needs a new
ticket gets its id from the lead (`h fleet reserve-id`): a worker cannot see the other slots.

## 6. Abort: loudly, with the resume command
On a cap, a failed preflight or anything you cannot resolve:
```bash
python3 .harness/bin/h state set-status <ID> --status aborted \
  --reason '<phase>: <what happened>: <what a human needs to decide>'
```
Update the handoff (continuation skill) with the current state and next steps, and print the exact
command that resumes the run. Say plainly which ACs are verified, which are not, and why the run
stopped. Never retry past a cap, never downgrade a gate, never report partial work as success.
