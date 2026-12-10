# commands/dispatch/ — Dispatch (Commands layer)

**Holds:** `verbs`: the table from each `h` verb to the command that runs it, and config loading.

**A module belongs here when:** It routes a verb to the command that runs it. Checked: it may import any Commands group.

The rules are in ADR-0005 and ADR-0006; the module view is `docs/architecture.md`.

| Module | Status | Why |
|---|---|---|
| `verbs.py` | NEW | The verb table behind `h` (ADR-0005): loads the config, runs `h selftest` itself and hands every other verb to its command module through one table (`COMMANDS`, which `module_view` reads as imports) from each verb or sub-verb to its module; only the hooks, `selftest` and `preflight` are called differently. `guard` and `subagent-stop` are dispatched before the config loads, so the hook still decides on a broken config. `h help` prints its usage |
