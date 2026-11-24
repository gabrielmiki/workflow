# bin/ — the scripts (stdlib Python 3.11+, entry point `python3 .harness/bin/h <verb>`)

| Script | Status | Why |
|---|---|---|
| `h` | NEW | One entry point means one permission rule |
| `config.py` | NEW | Loads and validates `config.toml`. Preflight fails on an invalid config and warns when `[runtime]` is missing for a runnable app |
| `state.py` | KEEP (generalised) | Single writer of the armed scope. Amendments need a reason, have a budget, and are grouped with `--break` |
| `guard.py` | KEEP (generalised) | Two tiers, deny wins, fail closed. Also blocks raw `git commit` while armed. The patterns come from config |
| `signals.py` | KEEP | Append-only store with a closed vocabulary. The store is denied to write tools (Tier B). `summary` gives `/harness-retro` the window's counts and pairings (amended vs unresolved blocks, gate failures per check, AC iterations, review dispositions per source) with their record ids, across several stores, deduplicated |
| `actrace.py` | ADAPT | G0 (`h trace`; named to avoid shadowing the stdlib `trace`). A language-neutral `@ac(ID:AC-NN)` tag replaces a framework marker. "No tests collected" counts as red, detected by `ac.no_tests_exit_codes` or `ac.no_tests_patterns`. `--expect red` for /ac-red, `--ac AC-NN` for one criterion. A verify-only area runs its `verify` commands instead |
| `commit.py` | KEEP (generalised) | The only commit path while armed. Runs the configured light and typecheck checks, then commits only the listed files |
| `proc.py` | NEW | Shared helpers: `{name}` placeholder filling, quoting, shell runs with timeouts, gate entries (`"cmd"` or `{run, when, cold}`) |
| `ticket.py` | NEW | `h ticket show · validate · sync`. `validate` checks the ticket format (TOML front-matter, `traces_to`, Gherkin with one `Then` per AC, ids, dependencies) in code, not in the prompt. `sync` mirrors the approved ACs and `allowed_paths` to the tracker (`local`: no-op · `github`: one issue comment via `gh` · `linear-mcp`: prints the block for the MCP) |
| `gate.py` | NEW | `h gate g0b · full · security`. G0b selects the touched areas' `test_dirs` plus `area_always` for `{area_dirs}`; G2 runs `gates.full`; `security` prints the scanner output for security-reviewer. Each records its gate in the state; G0b and G2 emit `gate_failure` per red command |
| `render.py` | NEW | `h render` generates `.claude/settings.json` from config; `--check` reports drift |
| `verdict.py` | NEW | `require <ID> <agents…> [--phase P]` exits 1 while a verdict from the current phase is missing. `file` is for agents without a SubagentStop hook. The review agents are listed in `[verdicts] agents` |
| `scopecheck.py` | NEW | G0-scope: the branch diff must stay within allowed paths plus amendments |
| `preflight.py`, `cycle.py` | KEEP | Environment check before spending tokens: config, tools, a clean worktree (evidence and signals exempt), an armed ticket that resolves, `[preflight].checks`. `h cycle <ID>`: the unattended `claude -p /ticket-run` with wall-clock and turn caps, never `bypassPermissions`, and with `--settings .claude/settings.json` because an untrusted workspace drops the project's allow rules (preflight warns about trust); success means the ticket reached `in_review` |
| `tracker/` | ADAPT | `local.py`, `github.py`. Linear is reached through MCP as a prose adapter |
| `review.py` | ADAPT | `h review review · shadow · dispose · finalize · show`. Fail-closed core: a clean worktree at the head SHA, schema validation, secret scan plus `[review] scan_patterns`, hidden markers counted only from the forge's own account, a moved head means blocked, one review per ticket, inline-comment fallback. The reviewer is `[review] command`; forges `github` (gh) and `none` (local). `shadow` (optional, off by default) runs the vendored six-lens `pr-review` skill read-only over the same head; its node builder takes the project's lens rules from `[review.shadow.lenses.*]` through `--lens-config` |
