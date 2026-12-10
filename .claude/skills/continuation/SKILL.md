---
name: continuation
description: >
  Use before ending a session, when context is filling, or when asked to create or update a
  handoff. Creates or updates exactly one ticket-keyed handoff at
  work/handoffs/<area>/<ID>-<slug>.md, and defines the handoff format (Consumer Summary, Agent
  Outputs, Post-mortem) for the whole loop.
---

# Continuation: the ticket handoff

A fresh session with a good handoff beats a stale session. Sessions degrade as context fills with
dead ends and superseded decisions; a handoff keeps only what the next session needs. This skill
writes handoffs and is the single definition of their format: every other step that mentions a
handoff points here.

## The file
- **Path:** `work/handoffs/<area>/<ID>-<slug>.md`. `<area>` is the ticket's area from
  `[areas]` in `.harness/config.toml`; create the folder if it does not exist.
- **Keyed on the ticket id**, so "update the handoff for X" always finds the same file. Dates go
  inside the file, never in its name.
- **One file per ticket.** For a ticket that already has a handoff, update it in place.
- **Markdown**, so agent outputs can be appended and people can skim it.
- Write it in `[project] language`; headings stay as below, so tools can find them.

## What goes in, and what stays out
- **Point, don't copy.** Reference specs, ADRs, commits and files by path or id. A copy goes stale;
  a pointer does not.
- **Redact.** No secrets, tokens, credentials or personal data, not even in an example or a log
  excerpt: the handoff is committed. Write `<redacted: what it was>` instead.

## Sections, in order
1. **Consumer Summary** (about 15 lines, stable): what the ticket produced: public interfaces with
   signatures, the invariants it upholds, gotchas. Downstream tickets read **only** this section,
   so it must stand alone. Keep it stable across updates; churn here breaks consumers.
2. **Context**: the ticket's goal in one or two sentences.
3. **Impact Analysis**: the modules and files touched, the riskiest points, the blast radius
   across areas, and the **dependency manifest** from `/ticket-load` (one row per dependency, with
   its kind and action).
4. **Progress**: each completed item with its outcome.
5. **Current state**: open blockers, and each key decision with its reason.
6. **Do-NOT-redo**: paths already tried and rejected, with why.
7. **Next steps**: in priority order, each with a file and function reference
   (`path/to/module::function`).
8. **Resume with**: the exact commands and skills the next session runs first (for example
   `/ticket-run <ID>` from the aborted phase, `git diff origin/<default_branch>...HEAD`).
9. **Environment and constraints**: how to run and test it, env vars, `allowed_paths`, and
   non-negotiables.
10. **Follow-ups**: one row per leftover item and where it went, filled at `/ticket-close`
    Step 11 (each row also emits a `follow_up` signal).
11. **Agent Outputs**: the reviewers' JSON verdicts, appended by the SubagentStop hook, newest last.
    The agents themselves never write files.
12. **Post-mortem**: a TODO until `/ticket-close`, then filled under the fixed headings below.

### Template

```markdown
# <ID>: <title>

## Consumer Summary
<about 15 lines: public interfaces with signatures, invariants, gotchas>

## Context
<one or two sentences>

## Impact Analysis
- Touches: <modules> · Riskiest: <points> · Blast radius: <areas>
- Dependency manifest:
  | Dependency | Kind | Declared in | Present? | Action |
  |---|---|---|---|---|

## Progress
- [x] <item> → <outcome>

## Current state
- Blockers: <…>
- Decisions: <decision>: <why>

## Do-NOT-redo
- <path tried>: <why it failed>

## Next steps
1. <action>: `path/to/module::function`

## Resume with
- `<command>`

## Environment & constraints
- Test: `<command>` · allowed_paths: <globs> · constraints: <…>

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
<!-- filled at /ticket-close Step 11: new_ticket · comment_on <ID> · bundle_into FU-n · drop: reason -->

## Agent Outputs
<!-- appended by the SubagentStop hook -->

## Post-mortem
<!-- TODO until /ticket-close -->
```

## The post-mortem
Filled at `/ticket-close`, inside this file. Each heading gets concrete items or "none", so the
harness-analyst can compare tickets:

```markdown
## Post-mortem
### What went wrong
<what happened · root cause · how it was caught>
### Finding files
<time spent locating code or docs, and the pointer that would have saved it>
### Missing automated checks
<a mistake a script or gate could have caught mechanically>
### Standards
<a judgement call a reviewer should enforce from now on>
### Expensive calls
<tool calls or outputs that cost much context for little value>
### Instructions that changed nothing
<steering text the run ignored or did not need: candidates for retirement>
### Missing information
<logs, data or access the run needed and did not have>
### Memory queue
- <memory file>: <one-line gist>
```

The **Memory queue** lists lessons for the agent's memory. They are applied after the merge by
`/ticket-pr-review`, because memory writes are refused while the guard is armed.

## Rebuilding code context in a fresh session
A new session has no memory of the diffs. Recover the state from git instead of trusting prose:
`git log --oneline origin/<default_branch>..HEAD`, `git diff origin/<default_branch>...HEAD`,
`git diff --name-only`. Put the ones that matter under **Resume with**.

## Context management
**Refresh the handoff at each checkpoint, not at 90%.** The model cannot run `/compact`: the user
does, or autocompact does (`[context] autocompact_pct` in `.harness/config.toml`, 50% by default).
So at every `/ticket-run` checkpoint (C1 after the approval, C2 between ACs, C3 after G2 green, C4
after the merge), refresh **Progress**, **Current state** and **Next steps** while you still have
the clarity to distil them. After a compaction the context hook re-injects exactly **Current
state** and **Next steps**, plus the ticket's phase and status, so those two sections must stand
on their own. When in doubt, hand off; a clean restart costs less than a decision made on
exhausted context.

Done when: the handoff exists at its path, every section is current, and **Resume with** names a
command that works.
