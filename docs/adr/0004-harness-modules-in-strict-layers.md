# ADR-0004: Harness modules sit in strict layers, with ports where projects differ

Status: superseded by ADR-0005 (2026-12-09). Accepted 2026-12-08.

## Context
ADR-0001 gave each concept one owner module. It said nothing about which way the modules may
depend on each other. A module view generated from the imports (`tools/module_view.py`,
2026-12-08) showed what that left:

- **Nine imports run from low-level modules up to the modules that use them.** Most of them are
  inside a function, which hides them from Python at load time but not from a reader:
  - `state` asks `audit` (the in_review precondition, ADR-0003) and `proofs` (routes at init);
  - `signals` asks `pause` (the retro summary);
  - `proc` writes a `gate_run` signal and reads the active ticket;
  - `config` runs the section checks of six modules;
  - `preflight` imports `fleet`;
  - `pause` imports `forge`;
  - `review` imports `canary`, which imports `review`.
- **Two import cycles follow from them.** One runs through 11 modules (from `state` and
  `signals` to `gates`, `proofs`, `audit` and `proc`), the other through 5 (`config`, `review`,
  `canary`, `fleet`, `ticket`).
- **Grouping the modules into nine concepts did not help.** Most concept pairs import each
  other, so a diagram by concept is as dense as one by module.

## Decision
Every module in `template/.harness/bin/` belongs to one layer. A module imports only from layers
below its own. Within a layer, imports are allowed but must not form a cycle.

| Layer | Holds | Modules (target) |
|---|---|---|
| 5 Entry | How the harness is called | `h`, `guard`, `context`, the verdict hook |
| 4 Many tickets | Runs that drive several tickets | `fleet`, `cycle` |
| 3 Commands | One module per verb | `ticket`, `actrace`, `scopecheck`, `gate`, `commit`, `mutant`, `verdict`, `audit`, `status`, `review`, `canary`, `pause.ask`, `retro`, `preflight`, `render`, `quiet` |
| 2 Records | What is on disk | `state`, `signals`, `handoff`, `gates` (ledger), `production`, `config` (load only) |
| 1 Rules | Pure decisions, no I/O | `scope`, `receipt`, `gates` (required, problems), `proofs`, `pause` (answers, spans), the silence rule |
| 0 Tools and ports | Helpers and the outside world | `clock`, `proc`, `scan`, `acrun`, `forge`, `tracker`, `sessions` |

- **Ports only where projects differ.** The forge, the tracker and the agent sessions
  (`claude -p`, tmux, the worktree tool) each sit behind one module with a small interface,
  so a project can swap them. The file stores get no port: they are the harness's own format.
- **The fleet is strictly above the single-ticket loop.** No module below layer 4 knows about
  slots or a fleet lead. `root=` names a checkout, not a slot, so it stays.
- **The guard stays light.** It imports `scope` and keeps its own state reader. It skips the
  layers in between, which the rule allows.
- **`bin/` stays one flat folder.** The layer of each module is declared in
  `tools/module_view.py`. Its `--check`, which the tests run, fails on an import that goes up.
  The imports that go up today are listed there as known exceptions. The check also fails when a
  listed exception no longer exists, so the list can only shrink.

```mermaid
flowchart TB
  subgraph L5["5 · Entry"]
    direction LR
    h["h · CLI"]; guard["guard · PreToolUse"]; ctx["context · compaction hook"]; stop["verdict hook · SubagentStop"]
  end
  subgraph L4["4 · Many tickets"]
    direction LR
    fleet; cycle
  end
  subgraph L3["3 · Commands"]
    direction LR
    ticket; actrace; scopecheck; gate; commit; mutant; verdict; audit; status; review; canary; ask["pause.ask"]; retro; preflight; render; quiet
  end
  subgraph L2["2 · Records"]
    direction LR
    state; signals; handoff; ledger["gates · ledger"]; production; config["config · load only"]
  end
  subgraph L1["1 · Rules, pure"]
    direction LR
    scope; receipt; grules["gates · required, problems"]; proofs; prules["pause · answers, spans"]; silence["silence rule"]
  end
  subgraph L0["0 · Tools and ports"]
    direction LR
    clock; proc; scan; acrun; forge; tracker; sessions
  end
  L5 --> L4 --> L3 --> L2 --> L1 --> L0
  guard -. "scope only" .-> scope
```

This is the design. `docs/architecture.md`, generated from the imports, shows the code as it
is and lists where it still differs.

## Alternatives
- **Ports and adapters throughout.** A pure core, use cases, and a port for every outside
  thing, the file stores included. It is the best for swapping tools and for tests with fakes.
  But for some 33 stdlib modules it adds a protocol and wiring at every verb, the guard would pay
  for the wiring on every write, and the migration changes most signatures. Rejected; its ports
  are kept only for the forge, the tracker and the sessions.
- **Vertical slices by ticket stage** (spec, build, prove, review, close, fleet, each a package
  over a shared kernel). Easy to find things. But the rules that cross stages (in_review needs
  the audit, done needs the receipt, the audit judges G0 and G1) become calls between slices,
  and rules drift into copies in each slice, which ADR-0001 exists to prevent. It also needs
  packages. Rejected.
- **The signal log as the only write**, with the state, the receipt and the gate ledger as folds
  over it. One write path, and history for free. But the guard would fold the log, or trust a
  cache, on every write, and it is a rewrite with a behaviour change, not a refactor. Rejected.
- **Packages per layer.** The hooks and the permission rule call `.harness/bin/h` by path, and
  the template is copied into every project. Packages would change every import and test for
  what the check already gives. Rejected while `bin/` stays under about 50 modules.

## Consequences
- The refactor is a series of moves, one commit each, behaviour unchanged. Each deletes its
  entries from the known exceptions. The target is reached when the list is empty:
  1. `proc` stops recording; `gate.run_checks` emits the slow-gate `gate_run` signal.
  2. A `retro` command takes `signals.summarize`; `signals` only stores and reads.
  3. `proofs` becomes pure: `declaration_error` and `judge` take records as arguments.
  4. `pause` splits: its rules stay in layer 1, `ask` (scan, arbiter, record) moves to layer 3.
  5. A `status` command takes `state.set_status`'s preconditions (ADR-0003, unchanged);
     `state` only writes.
  6. Each module checks its own config section; `cycle` (layer 4) collects the checks for
     `h config` and preflight, and `config` only loads.
  7. `h review canary` dispatches from `h` to `canary`, which ends the last cycle.
  8. A `tracker` port takes the tracker part of `ticket.sync`.
  9. A `sessions` port, only when a second agent tool must be supported.
  10. `forge.merged` takes the head to look for; `review` picks it with `receipt.merge_head`.
      (Found by the check: the one upward import the first nine moves left.)
- No CLI verb changes, so the commands, skills and hooks are untouched.
- A new module declares its layer in `tools/module_view.py`, or the tests fail.
- A later reference change is ported by concept (ADR-0001) and lands in the layer its code
  belongs to; the private port map records where.
