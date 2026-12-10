# ADR-0006: The code tree mirrors the layers and groups

Status: accepted, 2026-12-10. Amends ADR-0005 (its point "`bin/` stays one flat folder").

## Context
ADR-0005 puts the 44 modules of `template/.harness/bin/` in three layers and ten groups, and
`tools/module_view.py --check` holds the code to them. But the layers and groups live only in
two hand-kept tables in that tool (`LAYERS`, `GROUPS`); on disk, `bin/` is one flat folder.
That costs every change:

- **Where does a new module go?** Nothing on disk says. The author reads the ADR, picks a
  group, and edits two tables in a tool outside the template, or the tests fail.
- **An import does not say what it reaches.** `import state` reads the same whether it stays
  in its group or crosses into Records; only the check, run later, tells them apart.
- **Names carry the layer instead of the path.** `state` and `statecmd`, `signals` and
  `signalcmd`, `config` and `configcmd`, `gates` and `gate`: the suffix is the only hint which
  one is the command.
- **One README describes all 44 modules** (`bin/README.md`), in one table in no layer order.
- **No implementation view can be generated** from a tree that holds no structure, so it would
  have to be written by hand and checked by hand.

## Decision
**The tree under `bin/` is the module view: each layer is a package and each group a
subpackage. A module's layer and group are the folders it sits in, and nothing else declares
them.**

```
.harness/bin/
  h                    Entry
  commands/            Commands
    dispatch/          verbs
    many/              fleet, cycle, configcmd
    run/               ticket, preflight, retro, render, statecmd, signalcmd
    review/            review, lenses, canary, verdict, audit, status, ask
    gates/             actrace, scopecheck, gate, commit, mutant, quiet
    hooks/             guard, context
  core/                Core
    records/           state, signals, handoff, runs, config
    rules/             scope, receipt, proofs, pause, gates, production
    ports/             forge, tracker, sessions
    tools/             clock, globs, proc, scan, acrun
```

- **Entry stays `bin/h`.** The permission rule, CI, the skills, the docs and the installer all
  call `python3 .harness/bin/h`; it keeps putting `bin/` on `sys.path`, and so do the hook shims
  and `tests/support.py`. Nothing else is on the path.
- **Imports are absolute and name the package**: `from core.records import state`,
  `from commands.gates import gate`. Within a group too, so every import line shows the group
  it reaches, and a skip is visible in the diff before the check runs.
- **The packages are plain**: an empty `__init__.py` in each, no re-exports, no code. A
  re-export would let `core` be imported as a facade and hide which group is used.
- **`module_view` reads layer and group from the path.** `LAYERS` and `GROUPS` are deleted;
  what stays in the tool is what the tree cannot say: the order of the groups, their titles,
  `GROUP_IMPORTS`, the Rules purity, `OUTSIDE_ALLOWED`, `DISPATCH_TABLE`. A module outside a
  group folder, or a group folder the tool does not know, fails the check.
- **`verbs.COMMANDS` names dotted modules** (`"commands.gates.gate"`) and `module_view` reads
  them as imports, as now.
- **No renames.** Modules keep their names; `statecmd` and `state` now also differ by path.
- **One README per group folder**, holding that group's rows of today's `bin/README.md`;
  `bin/README.md` keeps the tree and links to them.
- **Tests stay flat in `.harness/tests/`.** Several test files cover more than one group; the
  implementation view maps each test file to the groups it imports.
- **The implementation view is generated** by `module_view` from the tree (this repo's
  top-level folders, and `bin/` with each module's file), like the module view.
- **An install from before this layout is upgraded, not merged by hand.** The installer
  learns to replace the harness-owned files and to delete the old flat modules (the 44 names
  of `bin/*.py` before the move, fixed in the installer). A shim left from the old layout
  imports a flat `guard` that is gone, and would block every write (it fails closed).

## Alternatives
- **A. Keep `bin/` flat (ADR-0005 as it stands).** No churn, but every cost in *Context*
  stays, and the implementation view must be written and checked by hand. Rejected.
- **B. Folders without packages**, every folder put on `sys.path`. Imports stay `import
  state`, so the churn is small, but the import line still says nothing, two modules may not
  share a name across folders, and the path order decides which one loads. Rejected.
- **C. One parent package** (`bin/harness/core/…`). Guards against a project package named
  `core` or `commands`, but `bin/` is first on `sys.path` in every harness process, and the
  harness runs project code only in subprocesses, so no such clash can happen; the parent
  would only lengthen every import. Rejected.
- **D. Layers as packages, groups as name prefixes** (`core/rec_state.py`). Half the folders,
  but the group is back in the name, and renames every module. Rejected.
- **E. Mirror the tree in `tests/` too.** Clean where a test file covers one group, forced
  where it covers several; splitting those files is a separate change. Not now.

## Consequences
- The change is a series of PRs, behaviour unchanged, full tests before each:
  1. `module_view` understands packages and dotted imports, and takes a module's layer and
     group from its folders when it is in one (the flat ones still from the tables).
  2. Core moves into `core/…`; its importers are rewritten.
  3. Commands move into `commands/…`, with `verbs.COMMANDS`, the hook shims, the path `verbs`
     uses to find `bin/` and `tests/`, and `gate`'s path to `h`. `LAYERS` and `GROUPS` go.
  4. The installer upgrades an older install (above).
  5. The implementation view is generated; the install and deployment views are written.
- `git mv` keeps each file's history; each move rewrites only import lines and the paths above.
- Adding a module is putting a file in a folder. Adding a group is a folder plus its place in
  the order and in `GROUP_IMPORTS`, in the ADR and in `module_view`.
- `mock.patch` targets and test imports name the dotted modules.
