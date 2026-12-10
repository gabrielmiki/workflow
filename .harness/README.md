# .harness/ — the agent-neutral machinery

Kept outside any agent's folder, so Claude Code, Codex, Cursor or CI can call the same scripts.

| Path | Holds | Project-specific? |
|---|---|---|
| `config.toml` | every project fact: ticket format, areas, paths, check commands, caps | **yes**: the only file the scripts read for project facts |
| `checklists/` | project lessons and invariants, in prose | **yes** |
| `bin/` | stdlib Python scripts behind one entry point, `h` | no |
| `review/` | cross-family reviewer prompt + output schema | no |
| `schemas/` | JSON schemas for verdicts, signals, ticket state | no |
| `tests/` | the harness's own tests (`h selftest`) | no |
| `run/` *(gitignored, created at runtime)* | active ticket state + pointer, diagnostics, full command logs (`run/logs/`) | — |

**Protected:** while a ticket is armed, the guard denies write tools on `.harness/**`, so a run can't
edit the machinery that constrains it.
