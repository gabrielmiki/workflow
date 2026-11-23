# Claude Code runtime adapter

This adapter supplies Claude-specific execution details for the shared PR review workflow in [../SKILL.md](../SKILL.md).

## Reviewers

- Dispatch six `Agent` calls in the same tool-call block with `run_in_background: true`.
- Use `subagent_type: Explore`. Resolve each specialist's model from the hashed trusted-installation or trusted-base snapshot of [policy.json](../policy.json) under harness `claude`, applying the lens override when present and otherwise the default, and pass that exact value as the `model` field on every `Agent` dispatch. Record the snapshot hash with the result.
- Use these stable descriptions: `PR Security Review`, `PR Requirements Check`, `PR Architecture Review`, `PR Test Coverage Review`, `PR Regression Check`, and `PR Performance Review`.
- Record dispatch time immediately before each call and completion time when each result arrives.
- Record the effective model reported for each completed call as `effective_model` in `results/<lens>.json`. Record `reasoning_effort` as `runtime-default` because this adapter does not configure a separate reasoning-effort setting. Surface both values per specialist in the summary's collapsed evidence audit.

Pass the shared specialist task contract with the matching packet path/hash. The packet is self-contained; do not add conversation history or another lens's evidence.

## Focused validation reads

Use `Grep`/`Glob` for symbol confirmation and `Read` for narrow file reads when validating packet evidence. These reads validate selected packet evidence; they do not broaden the review diff.

## User interaction

Posting and maintaining the skill's tagged GitHub review comments is the requested output. Use `AskUserQuestion` once before code/history changes or mutation of other authors' threads unless the user's request already names those exact operations. Return the GitHub summary URL and terminal status; do not offer a menu or generate a local report.
