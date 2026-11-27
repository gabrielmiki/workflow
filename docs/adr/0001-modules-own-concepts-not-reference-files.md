# ADR-0001: Modules own concepts, not the reference's files

Status: accepted, 2026-11-27

## Context
The replica began as a file-by-file port of a reference workflow, generalised. Later reference
changes were ported the same way, each mapped onto the replica file that had the same role.

An architecture review (2026-11-27) found the price of keeping that shape. Rules a caller must
get right are copied across modules: the effective scope six times, with the deny → evidence →
scope order re-coded in three of them (G0-scope let evidence files through where `h commit`
refuses them); the review receipt's phase guessed from its keys in five
places; the signal store read twice; the secret scan in two versions.

## Decision
A concept the harness relies on gets one module that owns it, even when the reference spreads it
across several files: `scope.py` (where a path falls), and, in this order, a scan module, one
signal store reader, config sections checked at `h config`, `receipt.py` and `forge.py`. Each
refactor keeps behaviour unchanged; a behaviour change it uncovers is its own commit.

## Alternatives
- **Keep the reference's file structure.** Ports stay near-copies, but each copy of a rule can
  drift on its own (the evidence gap in G0-scope is one that did).
- **Deepen inside the existing files** (the scope rule in `guard.py`). Fewer moved call sites,
  but commit, state and fleet would depend on the hook module.

## Consequences
- A later reference change is ported by concept, not by file: the private port map says where
  each piece of the reference's logic now lives.
- Each rule is tested once, through its module's interface (`tests/test_scope.py`).
- The guard, a hook on every write, stays light: `scope.py` imports nothing from the harness.
