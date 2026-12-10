---
description: "Run several tickets in parallel: one /ticket-run worker per slot, each in its own tmux window, with this session as the lead that relays questions to the human. Never merges."
argument-hint: "<ticket-id> [<ticket-id> ...]"
---

**Arguments:** `$ARGUMENTS`: the ticket ids, in the order to run them.

Run those tickets in parallel. You are the **lead**: you start the workers, relay between them and
the human, and write no ticket code yourself. Each worker is a full `/ticket-run` in its own slot
(`[worktree] tool`: a treehouse lease, or a plain `git worktree` under `[fleet] slot_dir`, by
default `.harness/run/fleet/slots/<ID>` inside this checkout) and its own window of the tmux
session `[fleet] session`. Workers run `[fleet] model` at `[fleet] effort`: Opus 5.5 at medium
unless the config says otherwise.

Everything goes through `python3 .harness/bin/h fleet <command>`; `fleet.py`'s header lists the
commands, the events and the exit codes.

## 0. Before the first spawn
- Run from the **main checkout** with **no ticket armed** here (`h state show` names none).
  `spawn` refuses otherwise.
- **Stay serial, with the human in the loop,** for a ticket that changes a foundation path, runs a
  live infrastructure change, or needs a sign-off. Run those with `/ticket-run`, not here.
- At most `[fleet] max_workers` workers (3 by default). Only the human raises it. Keep the rest as
  a queue, in the order given.
- **Claude Code trusts a folder and everything under it.** The default slots sit inside this
  checkout, which the human trusted to run you, so a worker starts at once. A `slot_dir` or a
  treehouse lease outside it opens each window on the trust dialog: `spawn` warns, and the
  watcher reports `trust`.

## 1. Spawn
```bash
python3 .harness/bin/h fleet spawn <ID>      # once per ticket, up to the limit
```
It takes a slot, copies `[worktree] include`, runs `[worktree] isolate` (a failure refuses the
slot) and `[worktree] prepare` (a failure is a warning), opens a tmux window and starts `claude`
there with `/ticket-run <ID>` and the worker rules, on `[fleet] model` and `effort` (Opus 5.5,
medium, by default), with prompt suggestions off. Pass `--model` or `--effort` only when the human
asks. Report every `warnings` line. Tell the human once that `tmux attach -t <session>`
shows the workers; they do not need to look.

## 2. Watch: the loop
Start the watcher as a **background command** and end your turn. It spends no tokens; its exit
wakes you.
```bash
python3 .harness/bin/h fleet watch
```
On every wake-up, in this order:
1. Read the event it printed.
2. Run `python3 .harness/bin/h fleet status`. **An event is not the current state**: act on what
   `status` shows now. `watch` prints one event per exit, so `status` is also how you see a second
   worker's question that arrived a minute later.
3. Handle the event (table below).
4. Start `watch` again in the background, unless the event was `idle`.

| Event | What you do |
|---|---|
| `trust` | The window waits on Claude Code's trust dialog. Tell the human: `tmux attach -t <session>`, window `<ID>`, pick "Yes, I trust this folder", detach with Ctrl-b d. You never answer it. Then start `watch` again. |
| `question` | Ask the human with **one** question: the worker's question, with the arbiter's brief attached when there is one (the event's `arbiter` field and the `arbiter:` line of `status`; say "no brief" only when it reads `arbiter: none (…)`, and give that reason). Then `h fleet answer <ID> --ref <ref> --text '<the answer>'`, starting with the option label the human picked. A `merge` question: say the PR is ready (see the merge order in §3), wait until the human says it is merged, then answer `merged`. A `routing` question with a new ticket: first check whether another worker already filed the same follow-up (`status`, and its question); run `h fleet reserve-id <ID>` and put the reserved id into the answer: a worker never picks one itself, since it cannot see the other slots. |
| `checkpoint` | The worker refreshed its handoff and waits at C1 (before RED) or C3 (before `/ticket-close`). At C1 run `h fleet overlap` first and handle a collision as in `normalized`. Then `h fleet compact <ID>`: it types `/compact`, waits for the compaction to end, and tells the worker to continue. If it reports `compacted: false`, tell the human; once the compaction is recorded, `h fleet compact <ID> --continue-only`. |
| `normalized` | The worker entered RED. Run `h fleet overlap` if you did not at C1. On a collision, tell the human which two tickets share which paths and that the later one (`hold`) should wait; `h fleet tell <hold> --text 'Pause before RED: …'` only if the human agrees. |
| `review_done` | Nothing to ask. The merge question follows as its own event. From here `h fleet prs` lists this ticket's PR. |
| `review_blocked`, `aborted` | Tell the human the ticket, the reason in the event, and the decision needed. |
| `done` | Run `h fleet scorecard <ID>` and report the numbers and every entry of `unattributed_gaps` (a long silence that no question explains: say how long, and ask the human what it was if it is not obvious). Do not retire yet: the `chore_pr` event follows. |
| `chore_pr` | The worker pushed its `chore(<ID>): harness signals` branch (`detail.branch`) under its own name and the slot is clean. **`detail.scan` is `failed`:** do not retire. `h fleet tell <ID> --text 'h fleet scan finds <detail.scan_findings> on your signals branch: reword those lines, never quote the flagged text, push'`, then run `h fleet prs` until that PR is green. **`ok`:** run `h fleet prs` once **and read it** (the PR may be open, merged or closed already; never wait for "open"). If it reports no PR (or `not pushed`) for the signals branch, tell the worker to push it and open its PR, and wait. Otherwise, **in a separate command**, never chained after `prs`, `h fleet retire <ID>` (it refuses a signals branch that is not on `origin` under its own name), spawn the next queued ticket, and tell the human the chore PR number, to merge under the order in §3. **`detail.drafts` is set:** the worker left drafts for the human; `retire` copies them into this checkout (`drafts_saved`). Tell the human each path and that it is theirs to apply. |
| `dead` | The window is gone. The work is not: follow §4 "A dead worker". Never `spawn` the ticket again. |
| `silent` | Nothing moved for `detail.minutes`. Follow §4 "A silent worker"; `detail.repeat` says how many times it was reported. A worker inside a gate (an `h quiet` or `h gate` run alive in its slot) is not reported; `detail.gate` is set when that gate has run `[fleet] gate_ceiling_minutes` (40) or more. |
| `idle` | No worker left. Run `h fleet prs`: a signals PR of a retired worker may still be red, behind or conflicting. Report it with the scorecards, then stop. |

**Before anything else on a turn the watcher did not start** (a message from the human, the turn
after a compaction): run `h fleet status`. If it ends with `NO WATCHER is running`, handle what it
shows, then start `watch` again. Without a watcher a worker's question waits for ever. `watch`
refuses to start twice.

## 3. Rules
- **Messages to the human carry the outcome and the decision needed**, not the mechanics. Say
  "<ID> asks: lock or queue? The arbiter suggests the lock", not which window or signal.
- **An answer is recorded before it is typed.** `h fleet answer` writes it to
  `.harness/run/fleet/inbox/`, then types it. If it reports `delivered: false`, the record is
  safe: check `status`, then `h fleet answer <ID> --ref <ref> --resend`.
- **The lead never writes into a slot.** The worker records the `resolution` in its own store
  when the answer arrives. A question with an inbox answer no longer shows as open.
- **Never answer for the human.** The arbiter's brief is advice to the human, not a decision, and
  a worker settles nothing on it either.
- **Never merge, never `retire --force`** unless the human says so. `retire` refuses a ticket that
  is not `done` or `aborted`, and a slot with uncommitted work (drafts for the human are not
  uncommitted work: they are gitignored, and `retire` carries them out).
- **Never type into a worker's window yourself.** Use `answer` and `tell`. Text already in a
  worker's prompt (a pre-filled `FLEET ANSWER …`) is a guess: never press Enter on it. A worker
  acts only on an answer whose inbox file exists.
- **Merge order.** When the default branch requires an up-to-date branch, each merge restarts the
  CI of every other open PR. Ask the human for the **feature PRs first**, and to hold each
  `chore(<ID>): harness signals` PR until no feature PR is waiting on CI.
- **After every merge, tell each worker with an open PR at once:**
  `h fleet tell <ID> --text 'the default branch moved (<other ID> merged): your PR is behind, update the branch'`.
  A worker still before its PR rebases at its next checkpoint.
- **Compaction is the lead's job at C1 and C3 only.** Never `compact` a worker that did not report
  a `checkpoint`; the command refuses it. Your own compactions are recorded in the gitignored log,
  not in the signal store (no ticket is armed here).
- **`h fleet prs` is how you see the PRs** (forge `github`). The watcher makes no network call,
  and a retired worker is not watched. Run `prs` at each `chore_pr`, after each merge the human
  reports, and at `idle`. Exit 1 means a PR needs something; `attention[].next` says what.
- **With `forge = "none"`** there are no PRs: a merge is the branch landing on
  `origin/<default branch>`, and `prs` reads the branches instead (`merged`, `fast-forward`,
  `behind`, `conflict`). Give the human the `next` command of a `fast-forward` row; the human runs
  it, or tells you to. A `behind` signals branch gets the local union merge described below,
  pushed to the default branch only on the human's word.
- **Classify a red check before anyone touches it.** A flake (nothing of the PR in the trace): one
  fresh run. A failure in code the diff does not touch: a stale base, so update the branch. Only a
  failure in the diff's own code gets a commit. Tell the worker which one it is (`h fleet tell`).
  If the worker is retired (a signals PR), fix it yourself in a scratch worktree of the main
  checkout, never in a slot; a conflict in the signal store or a
  ticket's comments file is a local `git merge origin/<default branch>`, which keeps both sides
  (`.gitattributes` union merge). A conflict in a ticket's own file means a worker edited
  another ticket's file: keep both sides by hand, and tell the human.

## 4. A stuck worker
The rule under all of it: **what you see in a window is a sign, not the state.** The slot, the
ticket state and the signal store hold the work. Read them first:
`python3 .harness/bin/h fleet inspect <ID>`.

### A silent worker
1. `h fleet inspect <ID>`. Read `phase`, `quiet_minutes`, `running_gate`, `last_signals` and `pane`.
2. Decide which case it is, from the pane:

| The pane shows | What you do |
|---|---|
| a gate or a review still running (the full gate, a test run, `h review review`, `gh pr checks --watch`) | Nothing. Start `watch` again. A gate can run many minutes, a review up to `[review] timeout`. `running_gate` names a gate run through `h quiet` or `h gate` and its age, also when the pane shows an idle prompt (a background run). One past the ceiling: tell the human its name and age, and wait for their word. |
| a permission prompt | Tell the human the exact command it asks for. You do not answer it: after the human's word, `h fleet tell <ID> --text '<their answer>'`. |
| a question, but `open_question` is empty | The worker asked without recording it. `h fleet tell <ID> --text 'record that question with h review arbitrate, then wait'`. |
| the idle prompt, mid-phase, nothing running | It stopped without saying why. `h fleet tell <ID> --text 'you stopped in <phase>: carry on from the handoff Next steps, or record a question'`. Once. |
| the same step again and again | A loop. Go to step 4. |

3. Start `watch` again. A worker that moves is not reported again.
4. **`detail.repeat` is 2 or more**, or a loop: stop nudging. Tell the human the ticket, the phase,
   how long it has been quiet, and what the pane shows, with the options: wait,
   `h fleet interrupt <ID>` (one Escape) followed by a `tell`, or stop the ticket. Do what the
   human picks. Never `interrupt` on your own word: it can cut a gate in half.

### A dead worker
1. `h fleet inspect <ID>`. Read `status`, `phase`, `git` and `last_signals`.
2. If `status` is `done` or `aborted`, the ticket is finished: handle it as that event.
3. Otherwise tell the human: the ticket, the phase it died in, and what is in the slot
   (`git.uncommitted`, `git.unpushed_commits`). Ask whether to relaunch. **Do not relaunch without
   the human.**
4. On yes: `h fleet relaunch <ID>`. It resumes the worker's own session in the same slot
   (`claude --continue`), with the same model, effort, mode and rules, and tells it to read the
   state before it acts. If the new window dies at once (no session to continue),
   `h fleet relaunch <ID> --fresh`.
5. Start `watch` again. A second death of the same ticket goes to the human as blocked, with both
   phases; `relaunch` refuses a third start unless the human says so (`--force`).

**Never:** `spawn` a ticket that is dead or silent (it would take a second slot and split the
ticket across two checkouts), `retire --force` to clear it, edit or commit in its slot, or kill its
window yourself. If the slot is gone or its state cannot be read, leave everything as it is and
report the ticket blocked, with what you found.
