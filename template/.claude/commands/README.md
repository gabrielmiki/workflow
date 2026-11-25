# commands/ — the per-ticket loop

| Command | Does |
|---|---|
| `ticket-load` | Fetches the ticket through the tracker adapter and reads only the deps' Consumer Summaries. Writes the dependency manifest and stops once at the ask-once gate |
| `ticket-normalize` | Writes Gherkin AC-NN and allowed_paths, runs `checklists/scope-sweep.md`, waits for human approval, then arms the guard. Writes the plan |
| `ac-red` / `ac-green` | Tagged failing tests, then one AC at a time, committed through `h commit` |
| `gate` | Matching reviewers (triggered by area and labels), then the full gate (`h gate full`) |
| `ticket-close` | Handoff + post-mortem, `h scopecheck`, rebase + merge-base check, PR, then `in_review` |
| `ticket-run` | The driver. Only G0 ∧ scope ∧ G0b ∧ G1 ∧ G2 leads to a PR. An area with `verify-only` runs its `verify` command instead of the test-first steps |
| `fleet` | Parallel `/ticket-run` workers, one per slot and tmux window, under this session as the lead. Relays questions, compacts at C1/C3, never merges (`h fleet`) |
| `ticket-pr-review` | One cross-family review (six lenses and a grouping-only organiser, or one reviewer in `single` mode), one correction batch with a proof per finding, then a human merges. `finalize` runs after the merge |
| `harness-retro` | Runs in a treehouse slot (git worktree as fallback). Produces proposals **and retirements**, applied only on approval. Counts come from `h signal summary` |
| `harness-triage` | From `/harness-retro` §3.5: three persona subagents, two rounds, one ranked plan (T1–T5, retirements, watchlist, dissent) that the human approves from |
