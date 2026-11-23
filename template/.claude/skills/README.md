# skills/

| Skill | Role |
|---|---|
| `prd-elicitation` | Interview before any spec. Output: a PRD with an FR/NFR register |
| `ticket-generator` | Turns the PRD into tickets: traced to FR/NFR, Gherkin ACs, dependency-ordered |
| `continuation` | The ticket handoff format: Consumer Summary, Agent Outputs, Post-mortem |
| `clear-review` | Cheap inline review after each AC |
| `agents-md-update` | Keeps AGENTS.md in sync when a ticket changes a convention |
| `pr-review` | Vendored six-lens PR review. Runs only as the optional read-only shadow step of `/ticket-pr-review` (`h review shadow`); never invoked directly |
| `lauren-tan`, `matt-pocock`, `kun` | Debater personas for `/harness-triage`, which reads them by path. Each fetches its persona files at run time. Model invocation is off, so they never load inside a ticket run |
