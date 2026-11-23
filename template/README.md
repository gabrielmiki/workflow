# template/ — what gets copied into a project

Everything under here is installed into a target repository. Only two places hold project facts:
`.harness/config.toml` and `.harness/checklists/`. Everything else is generic process and machinery.

| Folder | Role | Agent-specific? |
|---|---|---|
| `AGENTS.md`, `CLAUDE.md` | instructions every agent reads | no (CLAUDE.md is a pointer) |
| `.harness/` | the machinery: config, scripts, schemas, checklists | **no**: any agent with a shell can use it |
| `.claude/` | thin Claude Code bindings: commands, agents, skills, hooks | yes |
| `work/` | human-readable artefacts the loop produces | no |
| `docs/adr/` | why the harness is shaped this way | no |

Install it with `python3 install.py <repo>` from the harness repository root (see the root README).
This file describes the template and is not installed.
