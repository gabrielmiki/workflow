---
description: "Steps 11–12: close the handoff and its post-mortem, check scope, rebase, open the PR, move to in_review, then /ticket-pr-review. The human merges."
argument-hint: "<ticket-id>"
---

**Arguments:** `$ARGUMENTS`. The first word is the ticket id, written `<ID>` below.

Close **<ID>**.

`python3 .harness/bin/h state set-phase <ID> --phase close`

## Step 11: Close the handoff (continuation skill)
Use the **continuation** skill on the ticket's handoff:
- refresh **Progress**, **Current state** and **Next steps**, with file and function references;
- refresh the **Consumer Summary**: public interfaces, invariants, gotchas. Keep it stable;
  downstream tickets read only this section;
- complete the **Post-mortem** under its fixed headings;
- **queue memory updates instead of writing them.** The guard stays armed until
  `/ticket-pr-review` runs `finalize`, so writes to agent memory are refused now. Under
  `### Memory queue` in the post-mortem, list one line per lesson: the memory file (new or
  existing) and a one-line gist. `/ticket-pr-review` applies the queue after the merge.

Done when: every section above is current and the queue lists every lesson.

## Step 12: Scope check, rebase, PR
1. **Scope check (G0-scope):**
   ```bash
   python3 .harness/bin/h scopecheck <ID>
   ```
   Every file the branch changes must be inside `allowed_paths`, an amendment or `always_allow`.
   A violation is usually a shell write outside scope. Revert it, or amend with the reason if the
   AC truly needed it. Exit 0 is required.
2. **Rebase and check the base:**
   ```bash
   git fetch origin && git rebase origin/<default_branch>
   test "$(git merge-base HEAD origin/<default_branch>)" = "$(git rev-parse origin/<default_branch>)"
   ```
   If the merge base is not the tip of `origin/<default_branch>`, the branch was built on another
   unmerged branch. Stop and say so: that base lands first, then this branch rebases.
3. **Push and open the PR** against the default branch. The body follows `/ticket-run` §5. The
   ticket file, the handoff and `work/signals/` stay off the feature branch: they ship in the
   chore PR after the merge.
4. **Move to `in_review`**, not `done`:
   ```bash
   python3 .harness/bin/h state set-status <ID> --status in_review
   ```
   The guard stays armed and the ticket stays active for the cross-family review.
5. **Run `/ticket-pr-review <ID>`.** It reviews the PR head once, applies one correction batch, then
   stops at "ready for your merge". The human merges; `gh pr merge` is denied.
6. **After the merge**, run `/ticket-pr-review <ID>` again. It checks the merge, sets `done` and
   releases the guard (`done` is reachable only from `in_review`). Then ship the ticket file, the
   handoff and `work/signals/signals.jsonl` in a `chore(<ID>): harness signals` PR cut from a fresh default
   branch. They are the audit trail: amendments, gate failures, verdicts, dispositions.
   `/harness-retro` learns only from what was shipped.

Done when: the PR is open, `h state show <ID>` reports `in_review`, and `/ticket-pr-review` has
stopped for the human.
