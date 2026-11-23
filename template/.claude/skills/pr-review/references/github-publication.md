# GitHub publication contract

Use GitHub as the review UI while preserving machine evidence locally. All skill-authored content must carry an HTML marker so later runs update or reconcile rather than duplicate it.

## Summary

Upsert one issue comment containing the identity-bearing marker `<!-- pr-review:summary:<login> -->`, where `<login>` is the authenticated GitHub login. Find and update it only among comments authored by that same account. On the first run after this contract change, migrate a legacy `<!-- pr-review:summary -->` comment authored by the authenticated account in place by replacing its marker; never alter another author's legacy comment. Keep the summary scannable:

1. exact reviewed head and status;
2. disposition/severity counts with links to inline threads;
3. required verification, any summary-level verification blockers, and the requirements result;
4. blockers or the next human action;
5. concise positives and files reviewed without findings;
6. `<details>` evidence audit with packet hashes/coverage, fallback, proof keys, timings, discarded findings, and the reviewed head.

Insert `manifest.json.codeQuality.publicationSummary` after verification and before blockers. The trusted builder renders this compact section from `code-quality-v1`; do not reconstruct it from raw PR text. It reports change size, the lint collection status and mapped findings, suppression delta, structural/comment/type signals, the count of files omitted at evidence limits, and the optional large-change rationale and team acknowledgement. It must label missing trusted lint evidence as not collected rather than presenting zero mapped findings as a clean lint result. It is informational: never add its counts to finding or severity totals, verification blockers, score penalties, approval logic, or any threshold. An absent rationale is reported as absent, not as a defect.

Add a dedicated short “File-level findings” list for findings whose cited hunk is metadata-only. Link each item to the changed file when possible; these findings have `citation: "file"` and `line: null`.

Add a dedicated “Verification blockers” list when `proof.json` contains coordinator-owned `verification_blockers`. Each item shows the failed gate, proof key, summary, and sanitized evidence without a file or line citation. Never publish a verification blocker as an inline thread, mix it into severity or finding counts, or subject it to finding confidence and deduplication rules. Omit the section when every required gate passes.

Update the existing comment in place. Never create a second summary marker for the same PR and authenticated account; other accounts use their own identity-bearing markers.

## Required sanitization

Before every GitHub write, sanitize all PR-derived fields, including finding titles, descriptions, snippets, suggested fixes, and PR-template context. Neutralize `<!--`, `-->`, and every `pr-review:` marker-shaped token; skill markers may come only from the fixed templates in this contract. Collapse template context to one escaped line. Render snippets only inside fenced code blocks after applying the existing Markdown fence escaping. Run the existing secret-redaction pass over the complete published text so committed `ghp_*`, `sk-ant-*`, Authorization, and other secret-shaped values cannot be echoed into a comment.

## Inline findings

Publish each accepted content finding on its added diff line with:

````text
<!-- pr-review:finding:<stable-key> -->
<severity> **<title>** · `<rule_id>` · <actionable|nit|ambiguous>

<observed behavior and impact>

Evidence:
```text
<escaped snippet>
```
Suggested fix: <only when required by the finding contract>
Confirmed by: <specialist/integration sources>
````

Derive `stable-key` from normalized `rule_id`, path, and snippet hash—not the mutable line number. Use the current PR head as `commit_id`, the added path/line, and `side=RIGHT`. If GitHub rejects a now-outdated line, link the finding from the summary and mark it `outdated-location`; do not guess another line.

Before posting, fetch current-head review comments and threads. For each candidate:

- equivalent human or bot thread: link and do not duplicate;
- identical tagged finding: keep it and update only the summary;
- changed tagged finding: reply with the changed evidence rather than starting another thread;
- tagged finding no longer reproduced: reply with the verifying head/proof, then resolve only the skill-authored thread;
- ambiguous finding: leave open for a human decision.

Never edit or delete another author's content. Never collapse multiple unrelated findings into one inline thread.
Never publish a metadata-cited finding as an inline thread; it appears only in the summary's file-level findings list.
Never publish a verification blocker as an inline thread; it appears only in the summary's Verification blockers list.

## Remote-write integrity

Immediately before each write, confirm repository, PR number, and `headRefOid`. Record returned comment/thread IDs and URLs in the local ledger; a successful receipt makes retries idempotent. Stop on identity/head drift, permission errors, or partial writes and report exactly what succeeded.
