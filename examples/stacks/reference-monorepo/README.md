# reference-monorepo

The acceptance fixture for the harness. Each build phase must reproduce, with this config, the
behaviour of the private project the harness was distilled from:

| Behaviour | Config |
|---|---|
| Ticket ids `REF-n` | `project.ticket_pattern` |
| Tests tagged `@pytest.mark.ac("REF-n:AC-NN")` | `ac.tag` |
| Infra tickets verify by preview + policy, not test-first | `areas.infra.loop = "verify-only"` |
| Shared tests always run in G0b | `gates.area_always` |
| One shared test DB, so tests run serially | `gates.serial` |
| G1 mandatory | `runtime.required` |
| Cross-family six-lens review, arbiter (off) | `[review]`, `[review.lenses.*]`, `[review.arbiter]` |
| Signals shipped in a post-merge chore PR | `signals.delivery` |
| Harness work in treehouse slots | `[worktree]` |

Placeholders (`<team key>`, `<cross-family model slug>`) are filled locally and never committed.
