# agents/ — read-only reviewers

Contract: tools limited to `Read/Grep/Glob` (the evaluator also gets the probe), inputs handed in,
`BLOCKED — missing: […]`, a JSON verdict, `file:line` evidence, never a suppression as the fix.

| Agent | Role |
|---|---|
| `tdd-reviewer` | Checks AC testability and traceability: plan, RED and final modes |
| `architecture-reviewer` | Reviews plan and diff against ADRs and the dependency map |
| `security-reviewer` | Triages `gates.security` output and sensitive surfaces |
| `runtime-evaluator` | Drives the running app via `[runtime].probe`. Required unless config declares otherwise |
| `harness-analyst` | Turns signals + post-mortems into proposals and retirements |

Domain-specific incident agents (security or performance diagnosis) are not shipped. Bug tickets use the diagnosis method in `/ticket-normalize` instead.
