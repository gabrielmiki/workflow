# bin/ — the scripts (stdlib Python 3.11+, entry point `python3 .harness/bin/h <verb>`)

| Script | Status | Why |
|---|---|---|
| `h` | NEW | One entry point means one permission rule |
| `config.py` | NEW | Loads and validates `config.toml`. Preflight fails on an invalid config and warns when `[runtime]` is missing for a runnable app |
| `state.py` | KEEP (generalised) | Single writer of the armed scope. Amendments need a reason, have a budget, and are grouped with `--break` |
| `guard.py` | KEEP (generalised) | Two tiers, deny wins, fail closed. Also blocks raw `git commit` while armed. The patterns come from config |
| `signals.py` | KEEP | Append-only store with a closed vocabulary. The store is denied to write tools (Tier B) |
| `trace.py` | ADAPT | G0. A language-neutral `@ac(ID:AC-NN)` tag replaces a framework marker. "No tests collected" counts as red |
| `commit.py` | KEEP (generalised) | The only commit path while armed. Runs the configured light and typecheck checks, then commits only the listed files |
| `ticket.py` | NEW | `h ticket validate`: checks the ticket schema (`traces_to`, Gherkin, ids) in code, not in the prompt |
| `render.py` | NEW | `h render` generates `.claude/settings.json` from config; `--check` reports drift |
| `verdict.py` | NEW | `require <gate>` refuses to start the next gate while a verdict is missing. `file` is for agents without a SubagentStop hook |
| `scopecheck.py` | NEW | G0-scope: the branch diff must stay within allowed paths plus amendments |
| `preflight.py`, `cycle.py` | KEEP | Environment check before spending tokens. Unattended wrapper with caps; success means the ticket reached `in_review` |
| `tracker/` | ADAPT | `local.py`, `github.py`. Linear is reached through MCP as a prose adapter |
| `review/` | ADAPT | Fail-closed core: clean worktree, schema check, secret/PII scan, markers; a moved head means blocked. The reviewer is a config command; shadow review is optional |
