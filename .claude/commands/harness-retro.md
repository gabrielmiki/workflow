---
description: "Read the accumulated failure signals and propose harness improvements (and retirements). Run every ~5–10 tickets, outside a ticket run."
argument-hint: "[--last N | --since YYYY-MM-DD | --tickets A,B] [--direction <d>]...  e.g. --last 8 --direction autonomy"
---

Turn what the loop recorded about its own failures into concrete harness changes.

Run this **outside** a ticket run. While a ticket is armed, the guard denies writes to
`.harness/**` and `.claude/**`. That is correct: a run must not edit the machinery that
constrains it.

## 0. Worktree: harness work runs beside ticket work, not after it

The guard's state is per checkout. A ticket armed in the main checkout does not block
`.harness/**` in a separate worktree, so run the retro and its PR from a harness worktree, cut
from a fresh default branch (`[project] default_branch`, below `<default>`).

```bash
git fetch origin
```

The worktree tool is `[worktree] tool` in `.harness/config.toml`.

- **treehouse** (if configured and installed):
  ```bash
  treehouse get --lease --lease-holder harness-retro --json -b chore/harness-retro-<date>
  ```
  It prints `{"path": …, "lease_id": …}`. Keep both for the return.
- **Otherwise, `git worktree`:**
  ```bash
  git worktree add -b chore/harness-retro-<date> ../<repo>-harness-<date> origin/<default>
  ```

Then, in the new worktree:

1. Copy each file listed in `[worktree] include` from the main checkout, unless the tool already
   did. These are untracked files the tests need, such as env files.
2. If `[worktree] isolate` is set, run it. It gives the slot its own test resources (a database,
   a cache, ports). Confirm that it worked before the first test run. A failing isolate step
   must stop the retro here, because otherwise the slot shares the main checkout's test
   resources.
3. Agent memory is keyed by checkout path, so a new slot starts with none. To keep memory, link
   the slot's memory directory to the main checkout's, or let the worktree tool's hook do it.

Read an in-flight ticket's signals from the main checkout's store by absolute path, and never
write that store from here.

When the PR merges, push first, then return the slot:

```bash
treehouse return --if-lease-id <lease_id> <path>   # treehouse
git worktree remove <path>                         # git worktree
```

Leave the harness session first. If a return is refused because of uncommitted work, never retry
it in a loop.

## 1. Gather: counts come from code

```bash
python3 .harness/bin/h signal summary --last 8 \
  --store work/signals/signals.jsonl \
  --store <main checkout>/work/signals/signals.jsonl > <scratchpad>/summary.json
ls work/handoffs/*/*.md work/retros/
```

- **The window comes from `$ARGUMENTS`:** `--last N`, `--since YYYY-MM-DD` or `--tickets A,B`.
  The default is `--last 8`.
- **Two stores:** this worktree's store holds the signals already shipped to the default branch.
  The main checkout's store adds those of a ticket still in flight. Records are deduplicated by
  id.
- **Report the counts before any interpretation:**
  - total records;
  - records by type;
  - the tickets covered and the date range.
- **Thin evidence:** if `window.thin` is true (fewer than 30 records or fewer than 3 tickets),
  say so plainly and expect `INSUFFICIENT_EVIDENCE`. That is the honest answer early on, not a
  failure.

## 2. Analyse

Invoke the **harness-analyst** agent with:

- the window;
- the summary JSON;
- the store paths;
- the paths of the handoffs in scope;
- the earlier retro notes.

It is read-only and returns JSON. It proposes; it never edits.

Write the retro note at `work/retros/retro-<YYYY-MM-DD>.md`. If that file exists, use
`-2.md`, and never overwrite. Its sections:

```markdown
# Harness retro: <date>
**Window:** <first>→<last ticket>, <from>→<to> · **Records:** <n> · **Stores:** <paths>
## Counts
<by type; tickets covered; from the summary, verbatim numbers>
## Summary
<§3, your judgement>
## Approval
<§4: what the human approved, rejected or deferred, with the triage item ids>
## Agent Outputs
<the analyst JSON, verbatim>
```

## 3. Summarise for me

For each proposal, in rank order:

- the pattern and its **occurrence count across tickets**. A count of 1 is a watchlist item, not
  a proposal;
- the diagnosis, in one sentence;
- the **exact artifact** it would change, and what the change is;
- the expected effect and the risk.

Then the retirement candidates, separately. Do not skip this section because nothing looks
retirable: a harness that only ever grows is the thing this loop exists to prevent. If every
component is worth keeping, say that, with the reason.

State clearly which proposals you think are worth doing and which are noise. You have read
the signals, so don't just relay the agent's ranking. Check every count you repeat against the
summary.

## 3.5. Triage

Run `/harness-triage <date>`, passing on any `--direction` from `$ARGUMENTS`. Three persona
subagents debate the proposals in two rounds, and you write one ranked plan to
`work/retros/triage-<date>.md`, committed on the retro branch. The plan holds T1–T5, the
retirement decisions, the watchlist and the dissent. That plan, not the §3 summary, is the list I
approve from in §4.

## 4. Act only on my approval

Nothing here is applied automatically. Once I approve specific items from the triage plan:

1. **Branch.** Work on the retro branch from §0, in the harness worktree. It already holds the
   triage commit from §3.5. Never re-cut it.
2. **Scope.** Make exactly the approved changes: nothing adjacent, nothing "while we're here".
   A project fact (a path, a sweep, an invariant) goes in `.harness/checklists/` or
   `.harness/config.toml`. A command or agent file changes only when the *process* is wrong.
3. **Tests first.** Where the change is to a hook or a script, add or update its test in
   `.harness/tests/` first, and show it failing before it passes. Where it is a prompt or
   command, state the checkable acceptance criterion from the plan.
4. **Checks.** Run `python3 .harness/bin/h selftest`, `python3 .harness/bin/h render --check`
   and the project's full gate (`[gates] full`). Then fill `## Approval` in the retro note.
5. **One PR** holding the retro note, the triage plan and the approved changes.
   - Its body quotes the signal ids that justify each change.
   - Its title carries no ticket id (no match for `[project] ticket_pattern`), because a tracker
     may close the ticket from it.
   - Changes to foundation paths (`AGENTS.md`, `docs/adr/`) go in this same PR. They are blocked
     in-session by design.
6. **Upstream.** Mark each approved change `project` or `harness`. A `harness` change, one that
   is not a project fact, is worth porting to the harness source repository, so that other
   installs get it. Say which ones in the PR body.
