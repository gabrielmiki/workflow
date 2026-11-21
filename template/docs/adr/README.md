# docs/adr/

ADRs are foundation files: write tools are denied on them, and they change only through a reviewed
PR. Format: MADR (`NNNN-short-title.md`: context, decision, consequences, alternatives).

## When to write one
Write an ADR only when the decision is **all three**:
1. **hard to reverse**: undoing it later costs a migration, a rewrite or a broken contract;
2. **surprising without context**: a newcomer reading the code would ask "why is it like this?";
3. **a real trade-off**: there were credible alternatives, and something was given up.

A decision that fails any of the three belongs in a code comment, the PRD or the handoff instead.

## Glossary (optional)
A project with dense domain language keeps `GLOSSARY.md` at the root: one line per term, its
meaning, and the synonyms to avoid (`_Avoid_: …`). Terms only, no implementation detail. The spec
and review steps read it; `AGENTS.md`'s pointer map lists it.

Ships with `0000-harness.md`, which records why the loop is shaped this way.
