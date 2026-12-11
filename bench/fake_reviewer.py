"""The benchmark's fake cross-family reviewer (FR-91-05): a review with no findings.

    python3 fake_reviewer.py OUTPUT WORKTREE      (the prompt arrives on stdin and is ignored)

A trial's harness runs it as its ``[review] command`` (``mode = "single"``), so a run can reach
``in_review`` without a second model family. It writes the single reviewer's JSON
(``.harness/review/review-schema.json``) to OUTPUT, for the head checked out in WORKTREE. It
lives in the benchmark and is uploaded to ``/opt/bench``: the harness is never modified (NFR-91-04).
Stdlib only.
"""

import json
import subprocess
import sys


def main(argv):
    output, worktree = argv
    sys.stdin.read()
    head = subprocess.run(["git", "-C", worktree, "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=True).stdout.strip()
    review = {"schema_version": "1", "reviewed_sha": head, "review_complete": True,
              "incomplete_reason": "", "summary": "Benchmark fake reviewer: no findings.", "findings": []}
    with open(output, "w", encoding="utf-8") as f:
        json.dump(review, f)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
