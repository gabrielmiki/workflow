---
description: "Step 0: load a ticket, read its dependencies' Consumer Summaries, cut the branch from a fresh default branch, classify every dependency, and stop at the ask-once gate"
argument-hint: "<ticket-id>"
---

**Arguments:** `$ARGUMENTS`. The first word is the ticket id, written `<ID>` below.

Load **<ID>**. One ticket per session, in dependency order.

## 1. Read the ticket
Run `python3 .harness/bin/h ticket show <ID>`. It reads the ticket through the configured tracker
(`[tracker] kind`); for `linear-mcp`, fetch it with the tracker's MCP instead. Collect the
description, labels, branch name and dependency links (blocked-by, related).

For each dependency, read **only** the `## Consumer Summary` section of its handoff
(`work/handoffs/*/<dep-id>-*.md`). The rest of a handoff is history, not interface.

Done when: you can state the goal and each dependency's public interface.

## 2. Cut the branch from a fresh default branch
```bash
git fetch origin
git switch <default_branch> && git pull --ff-only
git switch -c <branch name>
```
`<default_branch>` is `[project] default_branch`. If the pull is not a fast-forward, stop and say so.

A blocked-by dependency whose code is not yet on `origin/<default_branch>` means this ticket waits
for it, or rebases onto it once it lands. The branch is always cut from the default branch, never
from another unmerged branch: a stack of unmerged branches turns the close into a reconciliation.

Done when: the new branch exists and its base is the tip of `origin/<default_branch>`.

## 3. Classify every dependency (the dependency manifest)
List every dependency the ticket declares: new packages, consumed contracts, blocked-by links.
Classify each one and pick its action:

| Kind | Check | If missing |
|---|---|---|
| **External package** | present **and pinned** in the manifest and lock file | `dep PR first` (manifests are foundation paths, so the change is its own PR off the default branch). Present but unpinned: `proceed + note` |
| **Internal code** (a blocked-by ticket's output) | `git branch -r --contains <sha>` shows `origin/<default_branch>` | `wait on <ID>` |
| **Undefined contract** (a symbol a dependency should provide) | grep for the symbol or module | `stub + track`, or block: the human decides |
| **Infra / runtime** (databases, buckets, keys, roles) | usually not checkable from the repo | `human-confirm infra` |
| **Config / secret** (setting, env var, secret reference) | grep the settings and env templates | add the setting, or flag it |

Write the manifest as a table: `Dependency | Kind | Declared in | Present? | Action`. Actions come
only from: `proceed` · `proceed + note` · `dep PR first` · `wait on <ID>` · `stub + track` ·
`human-confirm infra`. The manifest seeds the handoff's `## Impact Analysis`.

**Ask-once gate.** If any row is `dep PR first`, `stub + track` or `human-confirm infra`, ask the
human once for go/no-go, with your recommendation. Record the pause first,
`python3 .harness/bin/h review arbitrate <ID> --class technical --question-file -` with the rows
and your recommendation on stdin (`/ticket-run` "Every question to the human"), and resolve it with the answer
(`h signal resolve --ref <pause id> --as '<the answer>'`). The manifest classifies and asks; it never acts
on anything outward-facing (no dependency PR, no assumption that infra exists).

Done when: every dependency has a row, and any open gate has been asked.

## 4. Area and loop
The **area** is the `[areas.<name>]` whose `paths` match the ticket's scope (or the ticket's
`area:<name>` label, when it has one). The handoff path is
`work/handoffs/<area>/<ID>-<slug>.md`, with the slug taken from the title. It is created in
`/ticket-normalize`.

The area's `loop` decides the rest of the run:
- `tdd`: `/ac-red` and `/ac-green`, then the gates.
- `verify-only`: no RED/GREEN. G0 runs the area's `verify` commands instead.

## 5. Summary, then stop
Report:
- the goal;
- each dependency's public interface;
- the area, its loop and the handoff path;
- which reviewers `/gate` will need (structural paths, security labels or sensitive surfaces);
- the dependency manifest, and any ask-once gate still waiting for an answer.

Write no code. Stop after the summary.

Under `/ticket-run`, the summary does not end the run. An ask-once gate still waiting for an answer stops it,
as above; otherwise continue with `/ticket-normalize <ID>`.
