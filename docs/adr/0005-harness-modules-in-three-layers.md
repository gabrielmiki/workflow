# ADR-0005: Harness modules sit in three layers, and no import skips one

Status: accepted, 2026-12-09. Supersedes ADR-0004. Amended 2026-12-09: the groups carry an import
rule (see *Groups*). Amended 2026-12-10 by ADR-0006: `bin/` becomes a tree of
packages that mirrors the layers and groups.

## Context
ADR-0004 put the modules of `template/.harness/bin/` in six layers, grouped by kind of code:
tools and ports, rules, records, commands, many tickets, entry. A module could import from any
lower layer. Its ten moves removed every upward import and both cycles (main at 21f6763).

What it left is a stack the code does not follow:

- **76 of the 125 imports between layers skip at least one layer**, and all 38 modules take
  part, as importer or imported. They are not shortcuts. A command really runs git (`proc`),
  really computes a receipt step (`receipt`), really writes the state (`state`): 48 of the 76
  are commands, `fleet` or `cycle` importing a tool or a rule directly.
- **Layers 0 to 2 are not a stack under the commands.** They are three groups side by side that
  the commands use together. Six layers describe a dependency depth the code does not have.
- **Next-layer-only on six layers would need forwarding code.** About 48 functions in the
  records layer that only call a tool or a rule, so that commands never import them. Each
  fails the deletion test: removing it changes nothing but the layer count.
- **An exempt column of shared modules** (`clock`, `proc`, `signals`, `config`, `scan`) usable
  from every layer still leaves 42 skips on six layers. And `signals` and `config` read and
  write files: exempting them hides coupling rather than removing it.

A design review of the modules (deep and shallow modules, seams, leaked knowledge) found the
same: the skips come from the grouping, not from the code.

## Decision
Every module in `template/.harness/bin/` belongs to one of three layers. **A module imports
only from the layer directly below its own, or from its own layer without closing a cycle.**
No import skips a layer, and no module is exempt.

| Layer | Holds | A module belongs here when | Imports from |
|---|---|---|---|
| Entry | `h`: sets up the module path and makes one call into `verbs`. | It is the one command line people, skills and the permission rule call; each hook has its own shim (below). | Commands |
| Commands | One module per `h` verb or hook, in groups: dispatch, many tickets, run a ticket, review and close, gates, hooks. | A person, a skill or a hook asks for it by name. | Core |
| Core | What the commands work with, in groups: records, rules, ports, tools. | Commands use it, and it knows no verb. | Core only |

- **Groups.** They are declared beside the layers in `tools/module_view.py` and drawn as boxes
  inside their layer. *Amended:* each group imports only the groups below it in its layer,
  checked like the layers (`GROUP_IMPORTS`). A rule nothing checks lets the diagram drift from
  the code. Each order was already true of every import when it was added.
  - **Core:** Records imports Records, Rules and Tools; Rules imports only rules, `clock` and
    `globs` (below); Ports and Tools import only Tools; so nothing in Core imports a port.
    `gates` and `production` became pure rules in #53 and #52.
    *Amended (#50):* only `proc` starts an outside program. A port names the program and its
    arguments; `proc` runs it. Checked by `module_view` (`OUTSIDE_ALLOWED`); the list of
    modules not moved yet (`OUTSIDE_EXCEPTIONS`) is empty and stays so; only `verbs` imports a
    module by name at run time, from its `COMMANDS` table, which `module_view` reads as imports.
  - **Commands:** Dispatch (`verbs`) may import any group; then Many tickets, Run a ticket,
    Review and close, Gates, each importing only itself and the groups after it; Hooks imports
    only hooks. `configcmd` (config validation, #56) sits in Many tickets beside `fleet`, whose
    parser it runs. `lenses` stays in Review and close although it knows no verb: it reads the
    PR and refuses on a blocked forge through `forge`, a port, and nothing in Core imports a
    port (#48).
- **The rules stay pure, by a check instead of a layer.** A module in the Rules group imports
  only other rules, `clock` and `globs`. This keeps what layer 1 of ADR-0004 promised: a rule
  is tested without a disk.
- **The hooks are commands.** *Amended (#57):* each Claude Code hook runs a shim in
  `.claude/hooks/` that puts `bin/` on the path and imports its module directly, not through
  `h`: `pretooluse.py` imports `guard`, `subagent_stop.py` imports `verdict`, `context.py`
  imports `context`. The shims are a second entry point; `module_view` does not model them,
  because each makes one import and nothing else. `guard` and `context` sit in the Hooks group;
  `verdict` is a hook too (SubagentStop) but stays in Review and close, beside the verdicts it
  files. The layer of a module is about its imports, not how it is started; the guard stays as
  light as before, because import cost does not depend on a layer.
- **Ports only where projects differ**, as before: `forge`, `tracker`, `sessions`, in Core.
- **`bin/` is a tree of packages.** *Amended by ADR-0006, which replaced one flat folder:* each
  layer is a package (`commands/`, `core/`) and each group a subpackage (`core/records/`, …);
  `h` stays at the root of `bin/`. `tools/module_view.py --check`, which the tests
  run, fails on an import that goes up, skips a layer, or leaves the rules impure. The imports
  that still break the rule are listed there as known exceptions; the check fails when a listed
  one no longer does, so the list can only shrink.

```mermaid
flowchart TB
  subgraph E["Entry"]
    h
  end
  subgraph C["Commands"]
    direction TB
    subgraph dispatch["Dispatch"]
      direction LR
      verbs
    end
    subgraph many["Many tickets"]
      direction LR
      fleet; cycle
    end
    subgraph run["Run a ticket"]
      direction LR
      ticket; preflight; statecmd; signalcmd; retro; render
    end
    subgraph gates["Gates"]
      direction LR
      actrace; scopecheck; gate; commit; mutant; quiet
    end
    subgraph rev["Review and close"]
      direction LR
      review; lenses; canary; verdict; audit; status; ask
    end
    subgraph hooks["Hooks"]
      direction LR
      guard; context
    end
  end
  subgraph K["Core"]
    direction TB
    subgraph records["Records"]
      direction LR
      state; signals; handoff; runs; config
    end
    subgraph rules["Rules · pure"]
      direction LR
      scope; receipt; proofs; pause; ledger["gates"]; production
    end
    subgraph ports["Ports"]
      direction LR
      forge; tracker; sessions
    end
    subgraph tools["Tools"]
      direction LR
      clock; proc; globs; scan; acrun
    end
  end
  E --> C --> K
```

This is the design. `docs/architecture.md`, generated from the imports, shows the code as it
is and lists where it still differs.

## Alternatives
Each was judged on evolvability, simplicity, testability and observability.

- **A. ADR-0004 as it stands: six layers, any lower layer.** Simple, no new code. But any
  module may reach anything below it, so coupling grows without showing. Rejected.
- **B. Six layers, next layer only, with forwarding functions.** Honest layers, but some 48
  functions that do nothing, more surface to test, and every new use needs a forwarder first.
  Rejected; the worst on simplicity.
- **C. Three layers with `guard`, `context` and `h` in Entry.** Close to this decision, but 11
  imports skip a layer: the hooks read records directly. Moving the hooks into Commands, which
  costs no code, takes it to 3, all from `h`.
- **D. Six layers plus an exempt column** (`clock`, `proc`, `signals`, `config`, `scan`).
  Still 42 skips, so it needs B's forwarders too, and two mechanisms. Rejected.
- **E. Three layers plus an exempt column** (`clock`, `proc`, `signals`, `config`, `globs`).
  5 skips left. Fair on every criterion, but the column hides that `signals` and `config` are
  records with files behind them. Rejected for this decision, which reaches zero without it.
- **F. Ports and adapters throughout.** Rejected in ADR-0004 and again here: only the forge,
  the tracker and the sessions have a second implementation; a port for anything else is a
  seam with one adapter, and the guard would pay the wiring on every write.
- **Aspect-style weaving** (one generic signal per command run, added by a decorator) is not
  part of this decision. It cannot replace the domain signals, whose data comes from inside the
  command, and hidden behaviour costs simplicity. It can be decided later on its own.

## Consequences
- The refactor is a series of moves, one commit each, behaviour unchanged:
  1. `tools/module_view.py` declares the three layers and their groups, and checks the new rule
     and the purity of the rules. The three imports of `h` that skip Commands (`config`,
     `state`, `signals`) are its known exceptions. `docs/architecture.md` shows the new view.
  2. `statecmd` takes the command line of `state` (`h state …`, except `set-status`, which is
     `status`); `state` only reads and writes the state.
  3. `signalcmd` takes the command line of `signals` (`h signal emit|resolve|tail`); `signals`
     only stores and reads.
  4. `verbs` takes the dispatch table of `h`, config loading and `h config`; `h` sets the path
     and calls `verbs.main`. The known exceptions are empty.
  5. `globs` takes the glob language (`glob_to_re`, `matches_any`) from `scope`; `scope` keeps
     where a path falls.
- No CLI verb changes, so the commands, skills, hooks and the generated settings are untouched.
- A new module declares its layer and its group in `tools/module_view.py`, or the tests fail.
- The design review also found work that does not depend on the layers, tracked as issues: a
  lens runner module out of `review.py`, a `sessions` port at the level `fleet` works at, gate
  config parsing out of `proc`, and error types that cross many modules.
