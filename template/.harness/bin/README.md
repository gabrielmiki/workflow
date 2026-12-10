# bin/ — the scripts (stdlib Python 3.11+, entry point `python3 .harness/bin/h <verb>`)

The tree is the module view (ADR-0006): each layer is a package, each group a subpackage, and
`tools/module_view.py` reads a module's layer and group from its folder. Imports are absolute
(`from core.records import state`). Each group folder has its own README with a row per module.

```
bin/
├── h                 Entry
├── commands/         Commands
│   ├── dispatch/     Dispatch: verbs
│   ├── many/         Many tickets: fleet, cycle, configcmd
│   ├── run/          Run a ticket: ticket, preflight, retro, render, statecmd, signalcmd
│   ├── review/       Review and close: review, lenses, canary, verdict, audit, status, ask
│   ├── gates/        Gates: actrace, scopecheck, gate, commit, mutant, quiet
│   └── hooks/        Hooks: guard, context
└── core/             Core
    ├── records/      Records: state, signals, handoff, runs, config
    ├── rules/        Rules: scope, receipt, proofs, pause, gates, production
    ├── ports/        Ports: forge, tracker, sessions
    └── tools/        Tools: clock, globs, proc, scan, acrun
```

| Folder | Group |
|---|---|
| [`commands/dispatch/`](commands/dispatch/README.md) | Dispatch |
| [`commands/many/`](commands/many/README.md) | Many tickets |
| [`commands/run/`](commands/run/README.md) | Run a ticket |
| [`commands/review/`](commands/review/README.md) | Review and close |
| [`commands/gates/`](commands/gates/README.md) | Gates |
| [`commands/hooks/`](commands/hooks/README.md) | Hooks |
| [`core/records/`](core/records/README.md) | Records |
| [`core/rules/`](core/rules/README.md) | Rules |
| [`core/ports/`](core/ports/README.md) | Ports |
| [`core/tools/`](core/tools/README.md) | Tools |

| Script | Status | Why |
|---|---|---|
| `h` | NEW | One entry point means one permission rule. Entry layer: it sets `sys.path` and calls `verbs.main` |
