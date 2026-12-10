# Architecture: runtime view

<!-- Written by hand from the code in template/.harness/bin/ and template/.claude/. Runtime structure can't be generated from imports: check this file against the code when a process, store or outside call changes. -->

What *runs* when the harness works: the processes, the stores they read and write, the
outside services they call, and the connector on every edge. The module view
([architecture.md](architecture.md)) shows which module may import which; this view shows
which process runs those modules. The [element table](#elements) maps the two views. Where
each process runs, and what keeps it in bounds, is in the allocation view
([architecture-allocation.md](architecture-allocation.md)); the code's tree is in
[architecture-implementation.md](architecture-implementation.md).

One diagram per scenario, not one diagram of everything: run a ticket, review a PR, the
fleet. The layers of ADR-0005 are not drawn as components; they belong to the module view.

Every outside program starts in `proc` (#50); the diagrams name the module that asks for it.

## Legend

```mermaid
flowchart LR
  P["process"]
  S[("store")]
  O{{"outside service or tool"}}
```

| Connector | What crosses it |
|---|---|
| CLI call | arguments in; exit code and stdout out |
| hook call | JSON on stdin; exit code and stderr/stdout back |
| reviewer call | prompt on stdin; JSON in an output file; exit code back |
| tmux | open a window, type into it (`send-keys`), read its screen (`capture-pane`), close it |
| file | read, write or append a file |
| git | a `git` subprocess |
| gh | a `gh` subprocess to GitHub |
| treehouse | lease and return a worktree slot |

## Run a ticket

An agent session runs `/ticket-run <ID>`. Every harness action goes through `h`; Claude
Code starts the hooks on its own. `h cycle` is the same scenario, started headless: `h`
runs one `claude -p` as its child (no tmux), and that process is the agent session below.

```mermaid
flowchart LR
  agent["Claude Code agent session"]
  h["h (one per call)"]
  guard["guard hook"]
  verdicth["verdict hook"]
  ctx["context hook"]
  gatecmd["gate and check commands"]

  state[("run/state")]
  signals[("signals.jsonl")]
  handoffs[("work/handoffs")]
  tickets[("work/tickets")]
  config[(".harness/config.toml")]
  settings[(".claude/settings.json")]
  logs[("run/logs, run/running, run/active")]

  git{{"git repo"}}
  gh{{"GitHub (gh)"}}

  settings -- file --> agent
  agent -- hook call: PreToolUse --> guard
  agent -- hook call: SubagentStop --> verdicth
  agent -- hook call: PreCompact, SessionStart, PostToolUse --> ctx
  agent -- CLI call --> h
  agent -- file: Write/Edit, guarded --> tickets
  agent -- file --> handoffs

  guard -- file --> state
  guard -- file --> config
  guard -- file: append --> signals
  verdicth -- file --> handoffs
  verdicth -- file --> state
  ctx -- file --> state
  ctx -- file --> handoffs
  ctx -- file: append --> signals

  h -- file --> config
  h -- file --> tickets
  h -- file --> state
  h -- file: append --> signals
  h -- file --> handoffs
  h -- file --> logs
  h -- CLI call --> gatecmd
  h -- git --> git
  h -- gh: h ticket sync --> gh
```

- `guard` exits 2 to block a write; `verdict` and `context` always exit 0. Each hook is a
  shim in `.claude/hooks/` that imports its module directly, not through `h` (#57).
- `h commit` is the one commit path: it runs the AC's tests and the light checks, and commits
  with `git` only if all pass. The gates run on their own commands (`h trace`, `h scopecheck`,
  `h gate`).
- `h ticket sync` mirrors the approved ticket through the `tracker` port: `gh` for `github`, a
  printed block for `linear-mcp`, nothing for `local`/`none`.

### In order: `h commit`

`h commit <ID> [--ac AC-NN] -m <message> [--cold] -- <file>…`, the one commit path of an
armed run. Nothing is committed before the last step, but `[gates] fix` and the checks
may have rewritten the listed files by then.

```mermaid
sequenceDiagram
  autonumber
  participant A as Agent session
  participant GD as guard hook
  participant H as h commit
  participant S as run/state
  participant G as git repo
  participant P as project commands
  participant R as run/running, run/logs
  participant SIG as signals.jsonl

  opt the agent tries a raw git commit
    A->>GD: hook call: PreToolUse, Bash git commit
    GD-->>A: exit 2, use h commit
  end
  A->>H: CLI call: h commit ID --ac AC-NN -m message -- files
  H->>S: file: read the state
  Note over H: refuse -a, an empty list, and any harness, foundation,<br/>evidence or out-of-scope path (exit 2)
  H->>G: git: which listed files leave the index
  opt --ac given
    H->>P: CLI call: [gates] fix on the listed files (exit code ignored)
    H->>P: CLI call: the AC's tagged tests ([ac] run)
    alt no tagged test ran
      H-->>A: exit 2, finish RED first
    else the tests are red
      H->>S: file: bump ac_iterations
      H->>SIG: file: append ac_iteration (cause test)
      H-->>A: exit 1, or exit 3 at the cap: abort the run
    else the tests are green
      Note over H: go on to the checks
    end
  end
  loop each check of gates.light, then gates.typecheck, never stopping at a red one
    H->>R: file: running marker commit:NAME
    H->>P: CLI call: the check
    P-->>H: exit code and output
    H->>R: file: the check's log
    opt the check is red
      H->>SIG: file: append gate_failure (its cause)
    end
  end
  alt any check is red
    opt --ac given
      H->>S: file: bump commit_refusals (not an attempt)
    end
    H-->>A: exit 1, not committed
  else every check is green
    H->>G: git: add the listed files
    H->>G: git: commit --only the listed files
    H-->>A: exit 0
  end
```

- A check entry may run only when a listed file matches its `when` globs; `--cold` adds its
  `cold` flag.
- A slow check also leaves a `gate_run` signal. `fleet` reads the running markers to report
  what a worker is running.
- When a listed file leaves the index (deleted, or `git rm --cached`), it is not checked, and
  the commit takes the whole index, refused if the index holds any other file.
- `h commit` runs the AC's tests and the light checks only. The gates G0 to G2 run on their
  own commands: `h trace`, `h scopecheck`, `h gate`.

## Review a PR

`/ticket-pr-review` runs `h review review`: it reviews the head once and publishes one
comment-only review. Later verbs (`dispose`, `final`, `finalize`) record what happened to
the findings in the receipt. The reviewer sessions never get credentials and never see
GitHub: only `h` talks to the forge.

```mermaid
flowchart LR
  agent["Claude Code agent session"]
  h["h review"]
  node["evidence builder (node)"]
  lens["lens sessions (up to 6)"]
  single["single reviewer"]
  org["organiser"]
  arb["arbiter"]

  wt{{"throwaway worktree at the head SHA"}}
  git{{"git repo"}}
  gh{{"GitHub (gh)"}}
  state[("run/state: the receipt")]
  signals[("signals.jsonl")]
  handoffs[("work/handoffs")]
  rev[(".harness/review, checklists")]

  agent -- CLI call --> h
  h -- gh: PR view, diff --> gh
  h -- git: fetch, worktree add --> git
  git --> wt
  h -- file: diff, AC, inputs --> wt
  h -- CLI call --> node
  node -- file: packets --> wt
  h -- reviewer call --> lens
  h -- reviewer call: mode single --> single
  h -- reviewer call --> org
  lens -- file --> wt
  single -- file --> wt
  rev -- file: prompts, schemas --> h
  h -- file: receipt --> state
  h -- file: append --> signals
  h -- file: read --> handoffs
  h -- gh: post review --> gh
  agent -- CLI call: h review arbitrate --> h
  h -- reviewer call --> arb
```

- With `[review] mode = "single"`, one reviewer replaces the lenses and the organiser.
- With `[review] forge = "none"`, the `LocalForge` reads the local branch against the
  default branch and posts nothing: the `gh` edges disappear.
- The arbiter runs only for `h review arbitrate`, to advise on a human pause; `ask` records
  the pause.
- The organiser runs in an empty directory and sees only the lenses' findings.
- `h canary` runs the same lens sessions on a planted defect.
- The worktree is removed when the review ends.

### In order: `h review review`

`h review review <ID> <PR>`, step by step. Any step that blocks (a lens fails, `node` times
out, a leak is found, the forge refuses) records a blocked receipt and a `review_verdict`
signal, and publishes nothing.

```mermaid
sequenceDiagram
  autonumber
  participant A as Agent session
  participant H as h review review
  participant S as run/state
  participant GH as GitHub (gh)
  participant G as git repo
  participant W as review worktree
  participant N as evidence builder (node)
  participant L as lens sessions
  participant O as organiser
  participant SIG as signals.jsonl

  A->>H: CLI call: h review review ID PR
  H->>S: file: read the state (must be in_review) and the receipt
  H->>GH: gh: PR view (head, base, state)
  alt receipt already published for this PR
    H-->>A: exit 0, already reviewed
  else
    opt no pending receipt at this head
      H->>GH: gh: PR diff
      H->>G: git: fetch the head, worktree add --detach
      G-->>W: clean checkout at the head SHA
      H->>W: file: diff, AC text, inputs
      H->>N: CLI call: build-evidence-packets.mjs
      N-->>H: file: one packet per lens
      par six lenses, up to lens_workers at a time
        H->>L: reviewer call: packet on stdin, cwd the worktree, no credentials
        L-->>H: file: findings JSON
      end
      Note over H: drop findings under min_confidence, refuse leaks
      opt at least one finding kept
        H->>O: reviewer call: the findings only, in an empty directory
        O-->>H: file: groups and summary
      end
      H->>G: git: worktree remove
      H->>S: file: receipt (pending)
    end
    H->>GH: gh: PR view again
    alt the head moved
      H->>S: file: receipt (blocked)
      H->>SIG: file: append review_verdict (blocked)
      H-->>A: exit blocked, nothing published
    else the head is the same
      H->>GH: gh: find the review, or post one comment-only review
      H->>S: file: receipt (published)
      H->>SIG: file: append review_verdict (published)
      H-->>A: exit 0, published review, read it with h review show ID
    end
  end
```

- A pending receipt at the same head is reused, so a re-run after a failed post does not
  review again.
- If GitHub rejects an inline comment, the post is retried once with every finding in the
  summary.
- With `[review] mode = "single"`, steps 9 to 14 (packets, lenses, organiser) are one reviewer call on the whole diff.

## Fleet

A lead session (the human's Claude Code, running `/fleet`) drives several workers through
`h fleet`. Each worker runs "Run a ticket" in its own slot, with its own `h`, hooks and
`.harness/run/` under the slot.

```mermaid
flowchart LR
  lead["lead Claude Code session"]
  h["h fleet"]
  worker["worker: interactive Claude Code in a tmux window"]
  wh["worker's h and hooks"]

  slot{{"slot worktree"}}
  git{{"git repo"}}
  th{{"treehouse"}}
  gh{{"GitHub (gh)"}}
  fleetrec[("run/fleet")]
  slotrec[("slot's run/state, run/running, signals, handoff")]
  slotdrafts[("slot's work/drafts")]
  drafts[("work/drafts in the main checkout")]
  signals[("signals.jsonl")]

  lead -- CLI call --> h
  h -- git: worktree --> git
  h -- treehouse: lease, return --> th
  git --> slot
  th --> slot
  h -- tmux: open, send-keys, capture-pane, close --> worker
  worker -- runs in --> slot
  worker -- CLI call, hook call --> wh
  wh -- file --> slotrec
  worker -- file --> slotdrafts
  h -- file --> fleetrec
  h -- file: read --> slotrec
  h -- file: read --> slotdrafts
  h -- file: move at retire, never overwrite --> drafts
  h -- git: status, log in the slot --> slot
  h -- file: append --> signals
  h -- gh: PRs, through forge --> gh
```

- `[worktree] tool` picks the slot source: `git worktree`, or `treehouse` leases.
- `h fleet tell` and `h fleet answer` type into a worker's window; `h fleet inspect` reads
  its screen and its slot's state.
- A worker never merges. It leaves what the human must apply in its slot's `work/drafts/`;
  `h fleet retire` moves those files to the same paths in the main checkout, never overwriting
  one.
  The worker waits for the lead's message after the merge pause.
- `h fleet` reads each slot's own records (state, run markers, signals, handoff) to report on
  its worker.

### In order: one fleet worker

One worker from spawn to retire, as the lead drives it. Each `h fleet …` is its own `h`
process; the lead runs `h fleet watch` in the background, and its exit wakes the lead. The
worker meanwhile runs "Run a ticket" in its slot and never hears from the lead except by
tmux.

```mermaid
sequenceDiagram
  autonumber
  actor U as Human
  participant L as Lead session
  participant H as h fleet
  participant F as run/fleet
  participant SRC as git or treehouse
  participant SL as slot: checkout, state, signals
  participant W as worker (tmux window)
  participant GH as GitHub (gh)
  participant D as work/drafts (main checkout)

  L->>H: CLI call: h fleet spawn ID
  H->>F: file: read the registry (not already in, under max_workers)
  H->>SRC: git worktree add --detach, or treehouse lease
  SRC-->>SL: a clean slot
  H->>SL: file: [worktree] include files, then isolate and prepare commands
  H->>W: tmux: new window, interactive Claude Code running /ticket-run ID
  H->>F: file: the worker in the registry
  H-->>L: JSON: slot, window

  Note over W,SL: the worker runs "Run a ticket" in the slot, with its own h and hooks

  loop until no worker is left
    L->>H: CLI call, in the background: h fleet watch
    loop every interval, no tokens and no network
      H->>SL: file: read the slot's signals and state
      H->>F: file: heartbeat in watch.json
    end
    H-->>L: exit with one event
    alt question (an open human pause)
      L->>U: the worker's question
      U-->>L: the answer
      L->>H: CLI call: h fleet answer ID --ref PAUSE --text ANSWER
      H->>F: file: the answer in the inbox, before it is typed
      H->>W: tmux: type the answer
      W->>SL: file: the resolution, in its own store
    else checkpoint (C1 or C3)
      L->>H: CLI call: h fleet compact ID
      H->>W: tmux: /compact
      H->>SL: file: wait for compaction_resumed
      H->>W: tmux: FLEET CONTINUE
    else silent, or dead
      L->>H: CLI call: h fleet inspect ID, or relaunch ID
      H->>W: tmux: read the screen, or open the window again in the same slot
    else review_done, or done
      L->>H: CLI call: h fleet prs
      H->>GH: gh: PR view, for each PR not yet seen merged or closed
      H-->>L: what each PR needs
      L->>U: ready to merge
      U->>GH: the human merges
    end
  end

  L->>H: CLI call: h fleet retire ID
  H->>SL: git: status (clean, and the signals branch pushed)
  H->>D: file: move the slot's drafts, never overwriting one
  H->>W: tmux: close the window
  H->>SRC: git worktree remove, or treehouse return
  H->>F: file: the worker retired
  H-->>L: JSON: returned, drafts saved
```

- Other events (`aborted`, `review_blocked`, `normalized`, `trust`, `chore_pr`) follow the
  same shape: the lead reads `h fleet status`, then runs one `h fleet` command. `normalized`
  is followed by `h fleet overlap`, which reads every slot's scope.
- `h fleet tell ID --text …` types one instruction into a worker at any time.
- `h fleet prs` is the only `h fleet` command that calls the forge. With `[review] forge =
  "none"` it reads the branches on `origin` instead.
- The lead never writes into a slot, and the worker never merges.

## Elements

Each runtime component, what starts it, and the modules it runs. The layer column links
this view to the module view.

### Processes

| Component | Started by | Modules it runs | Layer (ADR-0005) |
|---|---|---|---|
| Claude Code agent session | the human; `h cycle` (`claude -p`); `h fleet` (tmux) | – (skills and slash commands) | outside the harness |
| `h` | the agent (CLI call), the human | `h` → `verbs` → one command module | Entry → Commands → Core |
| guard hook | Claude Code, PreToolUse | shim → `guard` | Commands · Hooks |
| verdict hook | Claude Code, SubagentStop | shim → `verdict` | Commands · Review and close |
| context hook | Claude Code, PreCompact, SessionStart (compact) and PostToolUse (Bash) | shim → `context` | Commands · Hooks |
| headless cycle agent | `cycle` → `sessions.ClaudeCode.run_headless` | runs "Run a ticket" | outside the harness |
| fleet worker | `fleet` → `sessions.Workers` (tmux) | runs "Run a ticket" in a slot | outside the harness |
| reviewer, lens, organiser and arbiter sessions | `lenses.run_session`, for `review` and `canary` | – (the `[review]` commands) | outside the harness |
| evidence builder | `lenses` (`node`, through `proc.run`) | – (`build-evidence-packets.mjs`) | outside the harness |
| gate and check commands | `proc` (`proc.sh` from `gate`, `commit`, `actrace`, `mutant`, `preflight`, `acrun`; `proc.run` from `quiet`) | – (the project's commands) | outside the harness |

### Outside services and tools

| Component | Reached by | Connector |
|---|---|---|
| git repo and worktrees | `proc` (`proc.git`; `canary` through `proc.run`) | git |
| GitHub | `forge` (PRs, diffs, reviews), `tracker` (issues) | gh |
| treehouse | `fleet`, through `proc.run` | treehouse |
| tmux | `sessions` | tmux |

### Stores

| Store | Path | Written by | Read by |
|---|---|---|---|
| tickets | `work/tickets/` (`[tracker] dir`) | the agent | `ticket`, `tracker`, `fleet` (`reserve-id`) |
| handoffs | `work/handoffs/` | `handoff`, `verdict`, the agent | `context`, `review`, `fleet`, `mutant`, `preflight`, the human |
| signals | `work/signals/signals.jsonl` | `signals` (append-only) | `retro`, `signalcmd`, `/harness-retro` |
| retros | `work/retros/` | the agent (`/harness-retro`) | the human |
| drafts | `work/drafts/` (`[fleet] drafts`) | fleet workers, in their slot; `fleet retire` moves them to the main checkout | `fleet`, the human, the lead |
| ticket state and receipt | `.harness/run/state/<ID>.json` | `state` (single writer) | most commands; the guard and context hooks |
| active ticket | `.harness/run/active` | `state` | `config`, `state`, `guard` |
| run records and logs | `.harness/run/running/`, `.harness/run/logs/` | `runs` | `runs.alive` (for `fleet`, in each slot), the human |
| fleet records | `.harness/run/fleet/` | `fleet` | `fleet` |
| config | `.harness/config.toml` | the human | `config`, read by every `h` call and the hooks |
| Claude Code settings | `.claude/settings.json` | `render` (`h render`) | Claude Code: hooks and permissions |
| review prompts and schemas | `.harness/review/`, `.harness/checklists/` | the human | `review`, `lenses` |
