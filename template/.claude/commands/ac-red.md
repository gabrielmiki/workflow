---
description: "Step 6 (RED): failing tests tagged @ac(<ID>:AC-NN), proven red for the right reason. No production code."
argument-hint: "<ticket-id> [AC-NN]"
---

RED for **$1**. `tdd` areas only; a `verify-only` area skips this step.

`python3 .harness/bin/h state set-phase $1 --phase red`

**Scope of this run:** with `$2` set, only that AC (the per-AC pilot: one AC RED, then its GREEN,
then the next AC). Without it, every AC.

## 1. Write the tests
Each test proves one AC and carries its tag, matching `[ac] tag`, namespaced with the ticket id:
`@ac($1:AC-NN)`. Put the tag wherever the language allows: a marker, the test name, a docstring or
a comment. G0 credits only `$1:`-prefixed tags; a bare `AC-NN` counts for no ticket, and other
tickets' tags in a shared file are ignored.

How the tests are written:
- Call the AC's approved **seam**. A test written at another interface is a plan change: say so.
- **Mock only at external boundaries**: the network, the clock, third-party services. When the AC
  is about stored state, test against the real store, so the test sees what the store actually does.
- Tests stay inside the test globs of `allowed_paths`.

## 2. Prove RED
```bash
python3 .harness/bin/h trace $1 --expect red [--ac $2]
```
Exit 0 means every AC in scope has a tagged test and those tests fail. Then read the failures:
each must be an **assertion** about the behaviour. An import error, a collection error or a missing
fixture proves nothing and is not RED.

## 3. Review the tests (tdd-reviewer, RED mode)
Invoke **tdd-reviewer** in `RED` mode with the ACs and the diff of the new tests and helpers only.
It looks for helper bugs that would cost GREEN attempts. Then:

```bash
python3 .harness/bin/h verdict require $1 tdd-reviewer --phase red
```

Fix every defect it reports in the tests and re-run step 2. Reviewing test code costs no AC
attempt.

Done when: `h trace --expect red` exits 0, every failure is an assertion, and the RED verdict has
no open finding. Report the AC → test mapping and stop. Write no production code.
