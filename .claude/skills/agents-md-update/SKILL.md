---
name: agents-md-update
description: >
  Use after a change to the repository's structure, agents, skills, commands or docs, or when a
  ticket changes a convention. Drafts the AGENTS.md update that keeps it in sync, for the human to
  ship in its own reviewed PR.
---

# AGENTS.md update

`AGENTS.md` is the one instruction file every agent tool reads. It is a foundation path
(`[paths] foundation`), so write tools are denied on it in every session. This skill drafts the
change; the human applies it in its own reviewed PR.

## Steps
1. Compare `AGENTS.md` with the repository as it is:
   - the agent roster against `.claude/agents/`;
   - the skill roster against `.claude/skills/`;
   - the commands section against `.claude/commands/` and `[gates]` in `.harness/config.toml`;
   - the pointer map against the docs, ADRs and `GLOSSARY.md` that exist.
2. Draft the smallest change that makes it true again. Prefer a pointer to a file over a copy of
   its content: every line of `AGENTS.md` is loaded in every session.
3. Remove what no longer exists or no longer changes behaviour.
4. Keep the file under 200 lines.
5. Show the human the exact diff and the commit message:
   `docs: update AGENTS.md: <short reason>`.

Done when: the human has the diff, and every roster and pointer in it matches the repository.
