# work/ — what the loop produces, for humans to read

| Folder | Holds | Tracked? |
|---|---|---|
| `tickets/` | `<ID>.md`, front-matter + Gherkin (only if `tracker.kind = "local"`) | yes |
| `handoffs/<area>/` | `<ID>-<slug>.md`: Consumer Summary, impact, agent outputs, post-mortem | yes |
| `retros/` | `retro-YYYY-MM-DD.md` | yes |
| `signals/` | `signals.jsonl`, append-only, written only by `h signal` (Tier B) | yes, shipped in a separate post-merge chore PR, never on the feature branch |

`tickets/`, `handoffs/` and `retros/` are in `always_allow`, so the loop can always record its evidence.
Like the signals, they ship in the post-merge chore PR, never on the feature branch.
