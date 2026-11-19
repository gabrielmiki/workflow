# workflow — a portable agentic harness

A per-ticket loop for coding agents: spec, then armed scope, then test-first implementation, then gates
ordered cheapest first, then a PR, an independent review, and a human merge. A retro loop improves the
harness from what each run recorded. It is technology- and project-agnostic: every project fact lives in
`.harness/config.toml` and `.harness/checklists/`.

| Path | What it is |
|---|---|
| `template/` | what gets installed into a project |
| `examples/stacks/` | filled `config.toml` files, one per stack |
| `examples/extras/` | optional, domain-specific add-ons |

Status: design and skeleton. The scripts are not implemented yet.

`private/` is gitignored. It holds analysis of the private project this harness was distilled from, and
must never be committed or published.
