---
description: "Steps 7–8 (GREEN): implement ONE AC, commit it through the gated commit, then the inline clear-review. Stop for review before the next AC."
argument-hint: "<ticket-id> <AC-NN>"
---

**Arguments:** `$ARGUMENTS`. The first word is the ticket id, written `<ID>` below. The second
word, required, is one AC id (`AC-NN`), written `<AC>` below.

GREEN for **<ID>**, **<AC>** only.

`python3 .harness/bin/h state set-phase <ID> --phase green`

## Step 7: Implement <AC>
Write the **minimum** production code, inside `allowed_paths`, that makes <AC>'s tests pass. Leave the
other ACs alone.

Check it: `python3 .harness/bin/h trace <ID> --ac <AC>` (exit 0 = <AC>'s tagged tests pass).

**Each red run is one attempt.** Record it before the next one:
```bash
python3 .harness/bin/h state bump <ID> --counter ac_iterations --key <AC>
python3 .harness/bin/h signal emit --type ac_iteration --ticket <ID> --phase green \
  --kv ac=<AC> --kv attempt=<n> --kv failure='<one line: what failed>'
```
The cap is `[caps] ac_iterations` (3). At the cap, stop and abort the run (`/ticket-run` §6): three
attempts mean the AC was specified or planned wrong, and a fourth will not fix that.

When it is green, commit through the gated commit, the only commit path while a ticket is armed:
```bash
python3 .harness/bin/h commit <ID> -m '<type>(<area>): <what> (<AC>)' [--cold] -- <every file you changed>
```
It runs every `[gates] light` and `typecheck` check on the listed files and commits exactly those
files only if all are green. A red check creates no commit and records a `gate_failure`: fix the
cause and run it again. Add `--cold` after a change that invalidates the type checker's cache
(dependencies, registered modules). Name files explicitly; `-a`, harness paths, evidence files and
files outside scope are refused.

Done when: <AC>'s tests pass and the commit exists.

## Step 8: Inline review (clear-review skill)
Use the **clear-review** skill on the commit's diff, with the ticket's ACs and `allowed_paths`
loaded so the Context dimension runs. A changed file outside `allowed_paths` is a finding.

Then **stop** so the human can review before the next AC. The next AC is `/ac-green <ID> AC-NN`.

Under `/ticket-run`, do not stop here: continue with the next AC. The gates (G0, G0-scope, G0b, G1,
G2) review the whole ticket before the PR opens.

**A guard refusal is a scope question.** If a change needs a file outside `allowed_paths`, read the
refusal: it gives the `h state amend` command. Amend only when the AC truly needs the path, with the
reason. Otherwise change the code, not the scope.
