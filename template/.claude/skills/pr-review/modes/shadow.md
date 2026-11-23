# Harness shadow mode (read-only)

In this harness the skill runs **only** as the shadow step of `/ticket-pr-review`, through
`python3 .harness/bin/h review shadow <ID>`. That command does Phase 0 itself: it freezes the
head the cross-family review saw, fetches the diff, and builds the evidence packets with this
checkout's `scripts/build-evidence-packets.mjs` (a guarded harness path, never the PR head's
copy). It then runs the coordinator through `[review.shadow] command`, read-only and with no
forge credential. Where this file and `SKILL.md` disagree, this file wins.

| `SKILL.md` section | In shadow mode |
|---|---|
| Publication (summary comment + inline threads) | **Disabled.** Return one JSON object matching `.harness/review/shadow-schema.json`. The harness stores it in the ticket's review receipt under `shadow`, and the implementer judges each finding (`confirmed_new` · `duplicate_of_primary` · `not_reproduced`) in the dispositions file. |
| `runs/pr-review/…` artifacts | The harness's temporary evidence root, deleted after the run. The coordinator writes nothing. |
| Phase 0 (freeze, diff, packets) | Done by the harness. The frozen head is the cross-family-reviewed SHA; the run is refused if the head has moved. |
| Phase 1 (gate, lint artifacts) | The full gate already ran green at G2 before the PR opened. Do not run it again; proof keys stay as the builder wrote them, and lint evidence is `not-collected`. |
| Contract sources | `.harness/checklists/review-focus.md` for every lens when it exists, plus the project's `[review.shadow.lenses.*]` `contract_sources` and path-triggered `[[review.shadow.sources]]`, all resolved from the trusted base. |
| Model policy | The model named in the prompt (`[review.shadow] model`, else `[review] model`) overrides `policy.json`. It must be from a different model family than the implementer. |
| Specialist dispatch | Six independent specialists in parallel (`dispatch: "parallel"`), per `modes/codex.md` or `modes/claude.md` for the runtime the command starts. Fall back to one lens at a time over its own packet (`dispatch: "sequential"`) only for a lens whose spawn failed. Never merge lenses. |
| Code edits, commits, thread replies | Never. This is a measurement step. |

**Success signal.** The shadow earns its cost when, across several PRs, it reports findings the
primary review missed, judged `confirmed_new` because they reproduce on the PR head with a probe
or an evidence packet, without adding human pauses. Each `review_disposition` signal carries
`source: "shadow:<lens>"` per shadow finding, so `/harness-retro` can count this and propose
keeping, tuning or retiring the step.
