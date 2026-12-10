# hooks/

| Hook | Role |
|---|---|
| `pretooluse.py` → `guard.main()` (policy in `guard.decide`) | Mechanical scope enforcement on every write tool and on Bash `git commit` |
| `subagent_stop.py` → `verdict.hook_main()` | Files each reviewer's JSON verdict into the ticket state and handoff, and counts it as an `agent_verdict` signal (a `BLOCKED — missing` answer is counted, not filed). `h verdict require` is the backstop: a missed verdict blocks the next gate visibly |
| `context.py` → `context.hook_main()` | `PreCompact`: records each compaction and warns inside an unsafe window (G1, review before dispose). `SessionStart` (compact): re-injects the armed ticket's phase and the handoff's Current state and Next steps. `PostToolUse` (Bash, `h state set-phase`): records the context size. Unarmed records go to the gitignored `.harness/run/logs/compactions.jsonl` |
