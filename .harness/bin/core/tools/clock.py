"""Time, one way: UTC, written as ISO 8601 to the second, read back timezone-aware.

Every record the harness writes (state, signals, receipts) is stamped with ``stamp()``; every
reader turns a stamp back into a moment with ``parse``, so two moments always compare.
"""

from __future__ import annotations

import datetime


def now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def stamp() -> str:
    """Now, as records store it: ``2026-11-27T18:08:36+00:00``."""
    return now().isoformat(timespec="seconds")


#: The oldest moment: what a record with no time counts as, so it is always stale.
EPOCH = datetime.datetime.min.replace(tzinfo=datetime.UTC)


def parse(text: str) -> datetime.datetime:
    """A stamp back to a moment. A trailing ``Z`` is UTC, and so is a stamp with no zone.
    Raises ``ValueError`` on anything else."""
    moment = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=datetime.UTC)
