# Source contract: GitHub issue #161 (gabrielmiki/workflow), section 'Required capture/storage contract'

Fetched 2026-12-23 with `gh issue view 161`. The Home Repo's docs/specs/run-feedback.md and docs/run-feedback.md are local to the Home Repo and unpublished (the issue says so); this issue section is the published form of the capture contract WF-170 implements.

## Required capture/storage contract

- Support local, Git-ignored storage at `<home-repo>/private/runs/<repository-key>/<run-name>/`, through an explicit `--runs-dir` argument.
- Repository key: sanitized execution-repository basename, hyphen, first 16 lowercase hexadecimal characters of SHA-256 of its canonical absolute root encoded as UTF-8. Same-name local clones must remain distinct.
- Preserve canonical `repository_root` in private identity metadata and distinguish the execution repository from the repository owning the skill. Define how this identity coexists with existing redaction rules; do not publish personal paths or redact away the identity needed for matching.
- Preserve session ID, skill, date, commit, dirty status, skill hash, and token information. Capture must establish which version actually ran. Hashing current files later is not sufficient evidence if the skill changed after execution; record provenance or refuse to claim execution-time identity when unavailable.
- A native session plus repository must identify exactly one captured skill execution. Multiple skill invocations, incomplete records, missing identity, and ambiguous context must fail explicitly rather than silently using the first skill in a transcript.
- Never restamp historical runs with the current skill version. Any migration requires a separate explicit plan.

