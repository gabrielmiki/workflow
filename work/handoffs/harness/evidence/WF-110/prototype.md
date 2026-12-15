# WF-110: what the prototypes showed (2026-12-14, git 2.43.0, gh 2.94.0)

## Git without the checkout (`prototype-git.sh`, a local bare repository as `origin`)
The checkout was on `feat/measured` with one unstaged and one staged change, and `origin/main` had moved on since the last fetch.
`git fetch --no-write-fetch-head origin +HEAD:refs/bench/base`, then `hash-object -w --stdin`, `read-tree` and `update-index --index-info` in a temporary index, `write-tree`, `commit-tree -p` and `update-ref <branch> <commit> ''`:
- the new branch's parent is the remote's tip, and its diff to it is the one added file;
- `git status --porcelain`, `feat/measured` and `main` are the same before and after;
- a second `update-ref` with an empty old value exits 128: an existing branch is never overwritten;
- a push to an unreachable remote exits 128, and the branch stays.

## gh
`gh repo view --json nameWithOwner,defaultBranchRef` answers for gh's default repository. `gh pr create --dry-run --head gabrielmiki:<branch>` is accepted for a branch of the same repository, with `base: main` unasked, and so is the head without an owner. `gh pr create --help`: an organisation as the head's owner is not supported.

## The scan (`prototype-scan.py`)
| planted | found |
|---|---|
| token value: raw, base64, base64 wrapped over lines, UTF-16, split over lines, split inside a JSON string | yes |
| token value: base64 of a text whose length is no multiple of 3, unpadded at the end | **no**: the last group was cut; the tail has to be padded |
| token format: raw, base64, split | yes |
| home path: raw, `\/`-escaped, UTF-16; in base64 | yes; **no**, for the same reason |
| username: as a word, as a folder, another case | yes; inside a longer word: not a hit |

On the 18 committed-to-be files of the six past paid runs (`report.md` and both `records.jsonl`): no hit, so no false alarm.

## Where the data goes
`.github/workflows/bench-smoke.yml` runs on `bench/**` (9 minutes), so a results PR with files under `bench/` would run it for nothing. `docs/benchmarks/` does not.
