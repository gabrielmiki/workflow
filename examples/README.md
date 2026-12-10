# examples/ — not installed by default

| Folder | Holds |
|---|---|
| `stacks/` | filled `config.toml` files. `reference-monorepo/` mirrors the setup this harness was distilled from: a Python backend, a mobile app and an IaC infra area |
| `extras/` | optional add-ons that are useful but domain-specific |
| `friction.md` | the friction log a pilot copies to `work/friction.md` (docs/evaluation.md) |

`extras/` candidates:
- a personal-data scanner as a pre-commit hook (emails, national-ID formats; allowlist with reasons)
- ADR invariants encoded as Semgrep rules (the pattern, not the rules)
- a reference `probe` implementation for an HTTP API + SQL backend
