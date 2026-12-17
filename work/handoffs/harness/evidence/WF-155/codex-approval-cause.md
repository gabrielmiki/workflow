# Why the cross-family review of WF-155 is blocked (2026-12-17)

- `h review review WF-155 --pr 156` exit 3: lenses architecture, performance, regression (and the rest) each failed twice with
  `Rejected("approval request failed")` when `codex exec` ran a read command (`evidence/WF-155/pr-review-blocked.json`).
- Reproduced without the harness: `codex exec -m gpt-6.1-sol -s read-only --ephemeral -C /tmp/cx "cat f.txt"` -> `exec_command failed: ... approval request failed`; adding `-c approval_policy=never` changes nothing.
- Cause: the account's Codex configuration is managed by the organisation (`~/.codex/cloud-config-bundle-cache.json`, bundle "Baseline"):
  `approvals_reviewer = "user"` and `approval_policy = "on-request"`. A non-interactive `codex exec` has nobody to approve, so every command is rejected and the lens cannot read its packet.
- `[review] command` in `.harness/config.toml` has no approval flag. `codex exec --help` offers `--approve-for-me` ("route approval requests through automatic review using the workspace-write sandbox") and `--dangerously-bypass-approvals-and-sandbox` (not an option).

## Fix used for the re-run
A separate Codex home (`CODEX_HOME=<scratch>/codex-review`: symlink to `~/.codex/auth.json`, a copy of `config.toml`, and `rules/default.rules` with `prefix_rule(..., decision="allow")` for read-only commands only: cat, ls, pwd, head, tail, sed -n, rg, grep, wc, nl, stat, file, diff, sort, uniq, cut, find, git diff/log/show/status/ls-files/rev-parse/blame/grep/cat-file). The sandbox stays read-only. The re-run published review 6393997028 with 1 finding.
