# commands/run/ — Run a ticket (Commands layer)

**Holds:** Setting a ticket up and keeping its records: the ticket file and its tracker mirror, preflight, the state and signal command lines, the retro summary, the generated settings.

**A module belongs here when:** It starts, records or inspects one ticket's run, outside the gates and the review. Checked: it imports only Run a ticket and Review and close.

The rules are in ADR-0005 and ADR-0006; the module view is `docs/architecture.md`.

| Module | Status | Why |
|---|---|---|
| `ticket.py` | NEW | `h ticket show · validate · sync`. `validate` checks the ticket format (TOML front-matter, `traces_to`, Gherkin with one `Then` per AC, ids, dependencies) in code, not in the prompt. `sync` validates the working copy and builds the mirrored block (the approved ACs and `allowed_paths`); `show` and `sync` reach the tracker through `tracker.py` |
| `preflight.py` | KEEP | Environment check before spending tokens: config (the section errors its caller passes in), tools, a clean worktree (evidence and signals exempt), an armed ticket that resolves, `[preflight].checks`, and every program the configured review runs (`review.executables`: in lenses mode also `node`, the organiser and the arbiter). An installed `codex` among them is asked its version and fails below 0.180.0 (`CODEX_MIN_VERSION`) or when the version cannot be read. `h preflight` passes in the section errors from `configcmd.section_errors` |
| `retro.py` | NEW | `h signal summary [--last N \| --tickets …] [--since …] [--store …]` (dispatched by `verbs`): gives `/harness-retro` the window's counts and pairings (amended vs unresolved blocks, gate failures per check and cause, AC iterations, review dispositions per source, minutes per phase, pauses, follow-ups, compactions, context size, reviewer verdicts) with their record ids, across several stores, deduplicated. It reads the store through `signals.load` and the pause waits through `pause` |
| `render.py` | NEW | `h render` generates `.claude/settings.json` from config; `--check` reports drift |
| `statecmd.py` | NEW | `h state init\|draft\|show\|amend\|set-phase\|bump\|expect\|release\|active` (dispatched by `verbs`): parses the arguments, calls `state` and prints the result (ADR-0005). `set-status` goes to `status.py` |
| `signalcmd.py` | NEW | `h signal emit\|resolve\|tail` (dispatched by `verbs`): parses the arguments, calls `signals` and prints the result; never raises, every failure is exit 2 (ADR-0005). `summary` goes to `retro.py` |
