# Harness mode: the six lenses are the cross-family review

In this harness the skill **is** the cross-family review of `/ticket-pr-review` when
`[review] mode = "lenses"` (the default), run only through
`python3 .harness/bin/h review review <ID>`. Where this file and `SKILL.md` disagree, this file
wins.

| `SKILL.md` section | In the harness |
|---|---|
| Phase 0 (freeze, diff, packets) | Done by the harness, with this checkout's `scripts/build-evidence-packets.mjs` (a guarded harness path, never the PR head's copy). The run is refused if the PR head moves before publication. After the builder runs, the harness appends a `packet-nonce: <32 hex>` line to the end of each lens packet: the lens echoes it as a read receipt, and a wrong or missing value blocks the review. |
| Phase 1 (gate, lint artifacts) | The full gate already ran green at G2 before the PR opened. Do not run it again; proof keys stay as the builder wrote them, and lint evidence is `not-collected`. |
| What each lens checks, and which hunks it receives | `references/reviewer-lenses.md` and the builder's stack-neutral selectors, plus the project's `[review.lenses.*]` path and hunk rules, notes and contract sources. Prefer a path rule: a keyword rule misses the hunk whose text has no keyword. |
| Specialist dispatch | **Six separate reviewer sessions**, one per lens, started concurrently by the harness through `[review] command`, each read-only with no forge credential and its own `.harness/review/lens-prompt.md` and `lens-schema.json`. A lens never sees another's work. A lens that fails `[review] attempts` times blocks the review. |
| Integration pass and deduplication | Replaced by the **organiser**: one session in an empty directory that receives only the lens findings (`organiser-prompt.md`). It may only group duplicates and name a topic; it never reads code, never drops, adds, re-words or re-scores. The harness checks that every lens finding is in exactly one group and builds the posted findings from the lenses' own text. |
| Confidence floor | `[review] min_confidence` (60 by default), not the 80% of `SKILL.md` invariant 8. Findings below it are dropped by the harness, mechanically, counted per lens and totalled in the `review_verdict` signal. The implementer settles each reported finding by a run before its disposition. |
| Publication (one summary comment + inline threads) | Done by the harness: one comment-only review whose summary has a section per lens, plus one inline comment per finding headed `**[<lens>] [<severity>] …**`. Never approve, never request changes. The implementer then disposes of every finding; a human merges. |
| Contract sources | `.harness/checklists/review-focus.md` for every lens when it exists, plus the project's `[review.lenses.*]` `contract_sources` and path-triggered `[[review.lenses.sources]]`, all resolved from the trusted base. |
| Model policy | `[review] model` overrides `policy.json`. It must be from a different model family than the implementer. |
| Code edits, commits, thread replies | Never, by any lens or the organiser. |

**Why the organiser cannot judge.** The lenses' value is independent judgement, so the step
that combines them is limited to grouping. The cost: no single reviewer sees the whole change
at once. Watch at retro whether confirmed fixes per PR drop, and measure any change to a lens
text, the lens prompt, the bar or the selectors with `h review canary` before shipping it.
