"""The review receipt: what ``h review`` recorded about a ticket's one cross-family review.

It lives in the ticket state under ``review`` and is written only through ``state.record_review``.
This module is the one place that knows its keys and which step it has reached. The step is
worked out from the keys, never stored (ADR-0002), so a receipt written before this module still
reads the same:

    none → pending → published → disposed → final → merged
                  ↘ blocked (replaces the receipt; a re-run starts again)

No I/O: callers read the state and write the receipt back.
"""

from __future__ import annotations

import hashlib
import json

NONE = "none"            # no review recorded
PENDING = "pending"      # reviewed, not yet published
BLOCKED = "blocked"      # the review could not be trusted or completed; nothing published
PUBLISHED = "published"  # on the PR, no dispositions yet
DISPOSED = "disposed"    # the implementer's dispositions recorded
FINAL = "final"          # the head the human will merge recorded
MERGED = "merged"        # the merge verified, the ticket done

#: The published line, in order. ``reached`` compares along it; pending and blocked are off it.
_LINE = (PUBLISHED, DISPOSED, FINAL, MERGED)


def of(state: dict | None) -> dict:
    """The ticket's receipt, or ``{}`` when none is recorded."""
    return (state or {}).get("review") or {}


def phase(receipt: dict) -> str:
    """The step ``receipt`` has reached."""
    if not receipt:
        return NONE
    outcome = receipt.get("outcome")
    if outcome != "published":
        return outcome if outcome in (PENDING, BLOCKED) else NONE
    if receipt.get("merged_verified_at"):
        return MERGED
    if receipt.get("final_at"):
        return FINAL
    if "dispositions" in receipt:
        return DISPOSED
    return PUBLISHED


def reached(receipt: dict, step: str) -> bool:
    """Has ``receipt`` got to ``step`` on the published line (or past it)?"""
    current = phase(receipt)
    return current in _LINE and _LINE.index(current) >= _LINE.index(step)


def first_dispose_head(receipt: dict, head: str) -> str:
    """The head the first ``dispose`` saw. A later dispose (after the human answered) keeps it, so
    ``final`` still shows the fixes made after the review as not reviewed."""
    return receipt.get("disposed_head") or head


def final_baseline(receipt: dict) -> str | None:
    """What ``final`` compares the merged head against: the first dispose's head (an older receipt
    has only ``final_head``)."""
    return receipt.get("disposed_head") or receipt.get("final_head")


def reopened(receipt: dict) -> dict:
    """``receipt`` as a dispose leaves it: back to *disposed*. A dispose after ``final`` (the human
    answered, fixes followed) moves the head, so ``finalize`` needs a fresh ``final`` first."""
    return {k: v for k, v in receipt.items() if k != "final_at"}


def merge_head(receipt: dict) -> str:
    """The head that must be in the default branch for the PR to count as merged."""
    return receipt.get("final_head") or receipt["reviewed_sha"]


def disposition_key(receipt: dict, dispositions: list[dict]) -> str:
    """The comment marker key for this set of dispositions.

    The first dispose is ``dispositions``. An identical re-run keeps the key it posted under, so it
    finds its comment and posts nothing. A changed one (after the human answered) gets a new key
    from its content: a new comment and a new record.
    """
    prior = receipt.get("dispositions")
    if prior is None:
        return "dispositions"
    if prior == dispositions:
        return receipt.get("disposition_key", "dispositions")
    return "dispositions-" + hashlib.sha256(json.dumps(dispositions, sort_keys=True).encode()).hexdigest()[:12]
