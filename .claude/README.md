# .claude/ — Claude Code bindings only (thin)

These files tell Claude Code *when* to call `.harness/bin/h`. They contain no policy logic.

| Path | Holds |
|---|---|
| `settings.json` | permissions + hooks, **generated** by `h render` from config.toml |
| `hooks/` | small shims calling into `.harness/bin` |
| `commands/` | the ticket loop as slash commands |
| `agents/` | the read-only reviewer subagents |
| `skills/` | PRD, tickets, handoff format, inline review |
