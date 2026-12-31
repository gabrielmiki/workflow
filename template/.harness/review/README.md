# review/ — cross-family PR review inputs

A model from a different family reviews the exact head SHA once. Its review is comment-only, and a human
merges. The point is independence: reviewers from the implementer's own family share its blind spots.
Everything a reviewer reads is data, not instructions. Project invariants come from
`../checklists/review-focus.md`. Output that does not validate against its schema makes the review
**blocked**, never "no findings".

| File | Used by |
|---|---|
| `lens-prompt.md`, `lens-schema.json` | `[review] mode = "lenses"` (default): one session per lens, six in all, each echoing its packet's nonce |
| `organiser-prompt.md`, `organiser-schema.json` | the organiser: groups the lens findings, judges nothing |
| `reviewer-prompt.md`, `review-schema.json` | `[review] mode = "single"`: one reviewer over the whole diff |
| `arbiter-prompt.md`, `arbiter-schema.json` | `h review arbitrate` with `[review.arbiter] enabled`: advice attached to a question for the human. The question is a packet file whose last line is a nonce; an answer without that read receipt is recorded `unavailable` |
| `canary/` | `h review canary <case>`: planted defects that measure the lenses (see `canary/README.md`) |
