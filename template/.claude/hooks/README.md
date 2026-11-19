# hooks/

| Hook | Role |
|---|---|
| `pretooluse.py` → `guard.decide()` | Mechanical scope enforcement on every write tool and on Bash `git commit` |
| `subagent_stop.py` → `verdict.file()` | Files each reviewer's JSON verdict into the ticket state and handoff. `h verdict require` is the backstop: a missed verdict blocks the next gate visibly |
