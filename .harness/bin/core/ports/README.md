# core/ports/ — Ports (Core layer)

**Holds:** The three places a project can swap: where PRs live (`forge`), where tickets are mirrored (`tracker`), the agent sessions (`sessions`).

**A module belongs here when:** Projects differ in the outside program behind it. Checked: it imports only Tools.

The rules are in ADR-0005 and ADR-0006; the module view is `docs/architecture.md`.

| Module | Status | Why |
|---|---|---|
| `forge.py` | NEW | Where PRs live: `GitHubForge` (gh) and `LocalForge` (`forge = "none"`: the branch against the default branch, nothing posted), with the hidden comment markers (only the forge account's own count) and `BlockedError` (a forge that cannot answer blocks; never "clean"). `for_config` builds the configured one; `h review` builds it once per command and passes it in (tests pass a fake). `h fleet prs` asks a forge that hosts PRs (`hosts_prs`) for PR status (`pr_status`), and one that does not for branch status (`branch_status`) |
| `tracker.py` | NEW | The tracker port, per `[tracker] kind`: `show` prints a ticket (`local`, `none`: the file is the record · `github`: `gh issue view` · `linear-mcp`: says to read it through the MCP) and `mirror` posts the approved spec (`local`, `none`: nothing to mirror · `github`: one issue comment via `gh` · `linear-mcp`: prints the block for the MCP; Linear is reached through MCP as a prose adapter). `settings` checks `[tracker]` (`TRACKER_KINDS`, `dir`) and raises `TrackerError`; `h config` runs it. Imports nothing from the harness |
| `sessions.py` | NEW | The agent-sessions port: `ClaudeCode` (`headless` for `h cycle`'s `claude -p`, `interactive` for a fleet worker with its settings and rules, `trusted` and `headless_trust_warning` from Claude Code's trust record, `on_trust_dialog`, `transcripts`, the `/compact` and Escape keys) and `Workers`, what `h fleet` does with an interactive worker (`start`, `send`, `interrupt`, `compact`, `screen`, `on_trust_dialog`, `windows`, `stop`, `attach`, and `last_wrote`, `trusted`, `label`, so `fleet` never touches the agent), with the tmux calls private behind it. `agent()` is the one place an adapter is chosen: a second agent tool is a second class there, with no change to `fleet`, `cycle` or `preflight`. The review's sessions are not here: the `[review]` command templates already name any CLI |
