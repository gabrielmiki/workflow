# Codex runtime adapter

This adapter supplies Codex-specific execution details for the shared PR review workflow in [../SKILL.md](../SKILL.md).

## Model policy

Resolve each specialist's model and reasoning effort from the hashed trusted-installation or trusted-base snapshot of [policy.json](../policy.json) under harness `codex`, applying a lens override when present and otherwise the default. Record the snapshot hash. When a per-worker override is unavailable, run the coordinator with the policy file's effective setting so reviewers inherit it, and report the effective model and reasoning effort when inheritance cannot be confirmed.

The model choice is a Codex runtime setting, not part of the reviewer's semantic contract or evidence packet.

## Parallel dispatch

Six simultaneous reviewers require seven active-thread slots including the coordinator. A fresh runtime with `[agents] max_threads = 8` has room for the six specialists plus the coordinator and one spare slot. Do not edit Codex settings from this skill.

Before dispatch, inspect the runtime's advertised capacity:

- Capacity at least 7 total threads: issue all six `spawn_agent` calls concurrently before waiting.
- Lower capacity: dispatch deterministic waves in this order: security, requirements, architecture, test coverage, regression, performance. Refill each free slot immediately. Never drop or combine a lens.

Use stable task names:

```text
security_check
requirements_check
architecture_check
test_coverage_check
regression_check
performance_check
```

For each `spawn_agent`:

- set `fork_turns: "none"` so the persisted evidence packet is the complete context and unrelated coordinator history is not copied;
- send the shared specialist task contract with the matching absolute packet path/hash;
- apply the policy override when the active tool schema supports it;
- record dispatch and completion timestamps outside the reviewer result.

For each completed specialist, record the worker's effective model and effective reasoning effort as `effective_model` and `reasoning_effort` in `results/<lens>.json`. Read them from worker result metadata when available; otherwise derive them from the effective per-worker override or inherited coordinator setting, not merely the preferred target. Surface both values per specialist in the summary's collapsed evidence audit.

Wait for all six results before the coordinator opens `packets/integration.md`. A replacement reviewer receives the identical task contract, packet path, and hash.

## Focused validation reads

Use the runtime's file-search and text-search tools, then narrow file reads for repository validation. Confirm type claims from focused proof or repository-defined typecheck output. These reads validate selected packet evidence; they do not broaden the diff scope.

## User interaction

Posting and maintaining the skill's tagged GitHub review comments is the requested output. Before code/history changes or mutation of other authors' threads, obtain one explicit batch authorization unless the user's request already names those exact operations. Return the GitHub summary URL and terminal status; do not offer a menu or generate a local report.
