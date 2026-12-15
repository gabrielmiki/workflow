---
description: "Step 6 (RED): failing tests tagged @ac(<ID>:AC-NN), proven red for the right reason. No production code."
argument-hint: "<ticket-id> [AC-NN]"
---

**Arguments:** `$ARGUMENTS`. The first word is the ticket id, written `<ID>` below. The optional
second word is one AC id (`AC-NN`), written `<AC>` below.

RED for **<ID>**. `tdd` areas only; a `verify-only` area skips this step.

`python3 .harness/bin/h state set-phase <ID> --phase red`

**Scope of this run:** with `<AC>` set, only that AC (the per-AC pilot: one AC RED, then its GREEN,
then the next AC). Without it, every AC.

## 1. Write the tests
Each test proves one AC and carries its tag, matching `[ac] tag`, namespaced with the ticket id:
`@ac(<ID>:AC-NN)`. Put the tag wherever the language allows: a marker, the test name, a docstring or
a comment. G0 credits only `<ID>:`-prefixed tags; a bare `AC-NN` counts for no ticket, and other
tickets' tags in a shared file are ignored.

How the tests are written:
- Call the AC's approved **seam**. A test written at another interface is a plan change: say so.
- **Mock only at external boundaries**: the network, the clock, third-party services. When the AC
  is about stored state, test against the real store, so the test sees what the store actually does.
- Tests stay inside the test globs of `allowed_paths`.
- **At most one of this ticket's ACs per test file.** `[ac] run` runs whole files (`{files}`), so
  the per-AC trace also runs every other test in the file. Under `red = "all"` the other ACs are
  still red at that point, and a correct GREEN would trace red and cost an attempt. Name the file
  after the AC (for example `test_<feature>_ac01.<ext>`). Helpers shared by several ACs go in a
  support module. Other tickets' tests already in a file are green and do no harm.
- **A negative claim names its outside observation.** A Then-step that asserts absence ("not
  logged", "nothing written"), ordering ("after the commit") or survival ("the record survives a
  failure") is checked from **outside the mechanism**: a second connection to the store, the
  rendered log text (not only its structured fields), a hostile client-chosen key, a receiver
  that really fails. A check that observes only through the code under test proves nothing, and
  the tdd-reviewer's RED mode refuses it.

## 2. Prove RED
```bash
python3 .harness/bin/h trace <ID> --expect red [--ac <AC>]
```
Exit 0 means every AC in scope has a tagged test and those tests fail. Then read the failures:
each must be an **assertion** about the behaviour. An import error, a collection error or a missing
fixture proves nothing and is not RED.

## 3. Review the tests (tdd-reviewer, RED mode)
Invoke **tdd-reviewer** in `RED` mode with the ACs and the diff of the new tests and helpers only.
It looks for helper bugs that would cost GREEN attempts. Then:

```bash
python3 .harness/bin/h verdict require <ID> tdd-reviewer --phase red
```

Fix every defect it reports in the tests and re-run step 2. Reviewing test code costs no AC
attempt.

Done when: `h trace --expect red` exits 0, every failure is an assertion, and the RED verdict has
no open finding. Report the AC → test mapping and stop. Write no production code.

Under `/ticket-run`, do not stop here: continue with GREEN. With `[ac] red = "all"` that is
`/ac-green <ID> AC-01`, then each AC in order; with `"per-ac"` it is `/ac-green <ID> <AC>` for the same AC.
