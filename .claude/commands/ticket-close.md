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

- **route every follow-up.** Fill the handoff's `## Follow-ups` table, one row per leftover item,
  collected from Next steps, plan revisions, reviewer minors, and review findings that were
  escalated or left unfixed:

  | id | source | decision | tracker_id |
  |---|---|---|---|
  | FU-1 | `<signal id, F-NN or section>` | `new_ticket` · `comment_on <ID>` · `bundle_into FU-n` · `drop: <reason>` | `<ID>` or — |

  Search the tracker first for an issue that already owns the item: `comment_on` beats a new
  ticket. With a local tracker, a `comment_on <ID>` is appended to `<tracker dir>/comments/<ID>.md`
  (create it; one dated block per comment, naming this ticket and its pause or FU id). **Never
  edit another ticket's own file**: two chore PRs that both edit it conflict, while the comments
  files merge by union (`.gitattributes`). A `new_ticket` under `/fleet` takes the id the lead
  gives (`h fleet reserve-id`); outside it, the next free id of the tracker folder. Ask the human to confirm the routing in **one** question, recorded with
  `h review arbitrate <ID> --class routing --question-file -` and the table on stdin
  (`/ticket-run` "Every question to the human"). File the confirmed rows, then emit one
  signal per row:
  `python3 .harness/bin/h signal emit --type follow_up --ticket <ID> --phase close --kv id=FU-1
  --kv source=<…> --kv decision=<new_ticket|comment_on|bundle_into|drop> --kv tracker_id=<…>`.
  **Do not go on to Step 12 while Next steps lists open items and the table is empty.** Link the
  filed ids from the Consumer Summary.

Done when: every section above is current, the queue lists every lesson, and every follow-up has a
row and a signal.

## Step 12: Scope check, rebase, PR
1. **Scope check (G0-scope):**
   ```bash
   python3 .harness/bin/h scopecheck <ID>
   ```
   Every file the branch changes must be inside `allowed_paths` or an amendment, and none may be
   an evidence file (`always_allow`: they ship in the chore PR). A violation is usually a shell
   write outside scope. Revert it, or amend with the reason if the AC truly needed it; an evidence
   file on the branch came from a hand commit, so ask the human to take it off. Exit 0 is required.
2. **Rebase and check the base:**
   ```bash
   git fetch origin && git rebase origin/<default_branch>
   test "$(git merge-base HEAD origin/<default_branch>)" = "$(git rev-parse origin/<default_branch>)"
   ```
   If the merge base is not the tip of `origin/<default_branch>`, the branch was built on another
   unmerged branch. Stop and say so: that base lands first, then this branch rebases.
3. **Run audit.** Write the PR body draft (`/ticket-run` §5), then check the run's claims against
   what the harness recorded:
   ```bash
   python3 .harness/bin/h audit <ID> --pr-body - <<'EOF'
   <the PR body draft>
   EOF
   ```
   It reports a required gate that never ran, whose last run was red or older than the last
   production commit, a G1 not proven by the declared routes, and a PR table that differs from the
   suite. On a finding, fix the run, not the claim: re-run the gate (after the last commit) and
   audit again. During the warm-up (the first `[audit] warmup` tickets, report-only) paste the
   findings into the handoff instead. Exit 2 means it could not audit: stop and ask the human why, recorded as a `technical`
   pause. Paste its
   `exceptions` (`accepted_gap`, `g1_exception`) under **Evidence** in the PR body.
4. **Push and open the PR** against the default branch. The body follows `/ticket-run` §5. The
   ticket file, the handoff, its `mutants/` diffs, its `evidence/` folder and `work/signals/` stay
   off the feature branch: they ship in the chore PR after the merge. With `[review] forge =
   "none"` there is no PR page: the body goes in the handoff, as its `## PR body` section, never in
   `work/drafts/` (that folder is for changes the human applies by hand) or a scratch folder.
5. **Move to `in_review`**, not `done`:
   ```bash
   python3 .harness/bin/h state set-status <ID> --status in_review
   ```
   It needs the audit of step 3 to have passed at this commit: a commit after the audit means
   running it again, and a `--report-only` you asked for does not count. The guard stays armed
   and the ticket stays active for the cross-family review.
6. **Run `/ticket-pr-review <ID>`.** It reviews the PR head once, applies one correction batch, then
   stops at "ready for your merge". The human merges; `gh pr merge` is denied.
7. **After the merge**, run `/ticket-pr-review <ID>` again. It checks the merge, sets `done` and
   releases the guard (`done` is reachable only from `in_review`). Then ship the ticket file, the
   handoff, **every mutant diff of this ticket** (`<the handoff's folder>/mutants/<ID>-*.diff`, the
   evidence G1 cites for a `pin+mutant` AC), its evidence folder (`<the handoff's folder>/evidence/<ID>/`),
   the comments it appended to other tickets (`<tracker dir>/comments/`) and `work/signals/signals.jsonl` in a
   `chore(<ID>): harness signals` PR cut from a fresh default branch. `git status --short` of the
   handoff folder must be empty after that commit. They are the audit trail: amendments, gate failures, verdicts, dispositions.
   `/harness-retro` learns only from what was shipped.

Done when: the PR is open, `h state show <ID>` reports `in_review`, and `/ticket-pr-review` has
stopped for the human.
