# canary/ — does the review see a defect that is there?

"No finding" looks the same for a clean PR and for a blind reviewer. `h review canary <case>`
plants known defects, runs the same lens pass a review runs, and counts what was caught. It
publishes nothing, records no signal and writes no ticket state. Each run is six reviewer
sessions.

Run it when a lens text, the lens prompt, `[review] min_confidence` or a `[review.lenses]`
selector changes, and compare against the last run. Not on every ticket. A model's output
varies between runs, so read one run as a sample, not a measurement.

## A case

A directory with:

- `case.json`: `expected`, one row per planted defect: `id`, `what`, `file`, `lines`
  (`[first, last]` on the planted commit) and optionally `lenses` (which may catch it; default
  all six). `[]` means nothing is planted: every finding is noise.
- `ac.md`: the acceptance criteria, as the review would receive them.
- `seeded.patch` (optional): the planted defects.
- and one of two bases:
  - `tree/` plus `change.patch`: a self-contained project. The harness commits `tree/` as the
    base (in this repository's object store, with no ref), applies `change.patch` and
    `seeded.patch` and commits them as one neutral `change` commit. Reviewed with the builder's
    default selectors, since `[review.lenses]` rules are written for this project's paths.
  - `base` and `head`: commits of this repository, normally an already-merged PR. The
    `seeded.patch` lands on `head` as a commit with `head`'s own message and author. Reviewed with
    this project's `[review.lenses]` rules.

**Blind by construction.** A checkout that holds `.harness/review/canary/` is refused: the lenses
would read the answers. Use a `head` from before the cases were committed.

**Scoring.** A finding counts for a defect when it is in the defect's file, inside its lines (or
file-level) and from one of its lenses, at or above the bar. A match under the bar is listed
as `below_bar`; every other finding is `extra`. Exit `0` every defect caught · `1` at least one
missed · `2` the case is malformed · `3` the lens run was blocked.

## Shipped cases

| Case | What it holds |
|---|---|
| `pagination-seeded` | A small paging module and its tests, with three defects: an off-by-one offset, a fail-open on an unknown account, and two weakened tests |
| `pagination-clean` | The same change with nothing planted: the noise baseline |
| `sharing-seeded` | A document read-access check and its tests, harder: a boundary flip and a fail-open on revoked group shares hidden in a tidy-up, and two tests that keep their shape but pass for the wrong reason |
| `sharing-clean` | The same change with nothing planted: the noise baseline for `sharing-seeded` |
