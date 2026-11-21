---
name: clear-review
description: >
  Use when asked to review code, before a commit, and after each AC in /ac-green. A fast inline
  review of a diff with the C.L.E.A.R. checklist (Context · Logic · Efficiency · Architecture ·
  Reliability) plus checks for the usual failures of AI-written code. Returns a verdict with
  file:line findings.
---

# C.L.E.A.R. review

A fast review of a diff, run in the working session, that catches the predictable failures of
AI-written code before CI or a heavyweight reviewer does: drift from the ticket, tests that prove
nothing, duplicated blocks, missing guards. It reviews correctness and maintainability; style
belongs to the formatters and linters in `[gates] light`.

It is the quick pass. The isolated, heavyweight verdicts come from the `/gate` agents
(architecture-reviewer, security-reviewer, tdd-reviewer).

## Input
The diff: the given one, or `git diff` and `git diff --staged`. When a ticket is armed, load its
ACs and `allowed_paths` (`python3 .harness/bin/h state show`); the Context dimension needs them.
Also read `.harness/checklists/review-focus.md` for the project's invariants.

## Context (reported on its own)
Does the change do what the ticket asked?
- Each AC has its behaviour in the diff.
- **No scope creep**: no feature, entry point or model the ticket did not ask for.
- **Scope**: every changed file is inside `allowed_paths`; a file outside is a finding. With no
  ticket in context, say so and judge against the user's stated goal.

Context findings are reported in their own section, before the others, and never merged with
them: a spec problem and a code problem need different fixes.

## Logic · Efficiency · Architecture · Reliability
- **Logic**: trace the happy path end to end, and at least one error path (invalid input, missing
  record, permission denied). Edge cases: empty collections, boundaries, absent fields, duplicate
  submissions.
- **Efficiency**: queries or calls inside loops (N+1), repeated identical calls that could be
  hoisted, fetching everything to count or test existence, per-request work that could run once.
- **Architecture**: logic in the right layer and module by responsibility (not only by import
  direction, which a linter may already enforce); every invariant in `review-focus.md` holds on
  the changed paths; no new god object.
- **Reliability**: errors caught at the right layer, never swallowed; a failing dependency degrades
  the request instead of crashing it; no unhandled absent value on the path a failure produces.

## Checks for AI-written code
Across the whole diff:
- **Duplication**: show near-identical blocks side by side with their `file:line`s and name the
  shared helper.
- **Shallow tests**: a test that asserts only a status code, never a value or a stored state.
- **Tautological tests**: the expected value is computed the same way the code computes it, so the
  test passes whatever the code does.
- **Implementation-coupled tests**: the test breaks on a refactor that keeps the behaviour (it
  asserts private calls, internal structure, call order).
- **Test tags**: each AC test carries its namespaced `@ac(<ID>:AC-NN)` tag; a bare `AC-NN` counts
  for no ticket.
- **Missing guards**: input validated before use, early returns on absent values.
- **Dead code** and unused imports the change introduced.
- **Inconsistent patterns**: the change diverges from a convention already used nearby.

## Smells (judgement calls)
Note these with `file:line`, labelled **judgement call**. On their own they never change the
verdict, and a convention written in the repository overrides them: long function, long parameter
list, duplicated code, divergent change, shotgun surgery, feature envy, data clumps, primitive
obsession, repeated switches, speculative generality, message chains, middle man.

## Output
1. **Verdict**:
   - `APPROVE`: clean, or only minor notes and judgement calls;
   - `REQUEST_CHANGES`: at least one major finding (wrong logic, missing guard, scope creep, a
     shallow, tautological or implementation-coupled test, N+1);
   - `BLOCK`: a broken invariant from `review-focus.md`, or a changed file outside `allowed_paths`
     that changes the ticket's scope.
2. **Context** findings.
3. **Code** findings by dimension (L, E, A, R, AI checks).
4. **Judgement calls.**
5. **Uncertain**: concerns without a `file:line`.

Every finding has a `file:line`, what is wrong and why it matters, and the concrete fix. A
suppression comment is never the primary fix; if one is ever defensible, the real fix comes first
and the suppression is a footnote with its justification.

```
Verdict: REQUEST_CHANGES

Context
- src/api/views.py:48: adds an export endpoint the ticket did not ask for (scope creep). Remove it
  or give it its own ticket.

Efficiency
- src/insights/service.py:31: a query inside the per-user loop (N+1). Fetch once before the loop.

AI checks: tautological test
- tests/test_total.py:22: the expected total is computed with the same sum() as the code. Assert a
  literal value derived by hand.
```

Done when: the verdict and every finding are reported. Under `/ac-green`, a `REQUEST_CHANGES` or
`BLOCK` is fixed before the next AC.
