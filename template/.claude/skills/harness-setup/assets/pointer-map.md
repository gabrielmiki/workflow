<!-- Rows for the AGENTS.md pointer map. Add a row only when the file or folder exists; `status: draft` docs are marked "(draft)". Keep each "Read when" to one clause. -->

| What | Where | Read when |
|---|---|---|
| Vision: why the product exists, who it is for | `VISION.md` | you need the purpose or a non-goal |
| Glossary: the project's words | `GLOSSARY.md` | a term is unclear; use these words in code, tests and tickets |
| System sketch: context, use cases, runtime, deployment, quality | `docs/sketch/README.md` | you need the system's boundaries or quality targets |
| PRD: requirements register (FR-NN, NFR-NN) | `docs/prd/PRD.md` | a ticket cites a requirement id |
| Architecture: modules, behavior, views, decisions | `docs/architecture/README.md` | a ticket cites a MOD, SEQ, ST, PT or IF id |
| Architecture decisions | `docs/adr/` | before changing anything an ADR covers |
| Delivery plan: milestones, slices, the Frontier | `docs/plan/README.md` | you need the next slice or the milestone's demo |
| Tickets | `<tracker dir>` | you are told a ticket id |

Precedence when two docs disagree: an ADR beats architecture prose, the PRD beats a ticket, a ticket beats the plan's slice row.
