# ADR-0002: The review receipt's step is derived from its keys, not stored

Status: accepted, 2026-11-27

## Context
The receipt (the ticket state's `review` record) goes pending → published → disposed → final →
merged, or blocked. No field says which step it is at: each step adds keys (`dispositions`,
`final_at`, `merged_verified_at`). Five places guessed the step from those keys, each in its own
way (`dispose`, `final`, `finalize`, `review`, and the context hook's unsafe-compaction window).

Receipts already exist in installed projects' state files.

## Decision
`receipt.py` works the step out from the keys in one function, `phase(receipt)`, and every caller
asks it (`reached(receipt, step)` for "at least this far"). Nothing new is written to the receipt.

## Alternatives
- **Store the step** (`"phase": "disposed"`, set at each move). Clearer to read in a state file,
  but every receipt written before it lacks the field: reading would need a migration, and two
  sources of truth (the field and the keys) could disagree.

## Consequences
- A receipt written by any earlier version reads the same; no migration code.
- A new step means a new key and one more line in `phase`, never a schema change.
- The keys stay the contract: renaming one is a breaking change to installed state files.
