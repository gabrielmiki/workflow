# commands/hooks/ — Hooks (Commands layer)

**Holds:** What Claude Code's hooks run: the write guard, and the compaction and context hooks. Each hook's shim in `.claude/hooks/` imports its module directly, not through `h`; `verdict` (SubagentStop) is a hook too but sits in Review and close.

**A module belongs here when:** A hook calls it, and it must stay cheap to import. Checked: it imports only other hooks.

The rules are in ADR-0005 and ADR-0006; the module view is `docs/architecture.md`.

| Module | Status | Why |
|---|---|---|
| `guard.py` | KEEP (generalised) | The PreToolUse hook: turns `scope.classify` into allow or block (Tier A always, Tier B and the scope while armed), fails closed, and blocks raw `git commit` while armed. Keeps its own state reader on purpose, so a write does not load `signals` |
| `context.py` | NEW | The context hook (`.claude/hooks/context.py`): records compactions and warns in an unsafe window, re-grounds the session from disk after one, records the context size at each phase change. Unarmed records go to `.harness/run/logs/compactions.jsonl` |
