# schemas/ — one shape per record type

- `verdict.schema.json`: every reviewer agent's output (`verdict`, `findings[]` with `file:line` + evidence)
- `signal.schema.json`: signal records and the closed `type` vocabulary
- `state.schema.json`: ticket state (`allowed_paths`, ACs, amendments, counters, verdicts, gates)

Shared by every script, hook and agent, so a shape is defined once.
