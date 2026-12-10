"""The glob language for repository paths: ``*`` stays in one folder, ``**`` crosses folders.

Every module that matches a path against a configured glob uses these two functions: the armed
scope (``scope``), the config checks, the production rule, the gates and ``h commit``. Pure: it
imports nothing from the harness (ADR-0005, move 5).
"""

from __future__ import annotations

import re


def glob_to_re(pattern: str) -> re.Pattern[str]:
    """Translate a path glob to a regex where ``*`` does **not** cross a separator.

    ``fnmatch`` is unusable here: its ``*`` matches ``/``, so ``src/tests/*.py`` would
    authorise ``src/tests/deep/anything.py``. A trailing ``/`` means everything beneath;
    ``**/`` also matches zero directories.
    """
    pattern = pattern.strip()
    if pattern.endswith("/"):
        pattern += "**"
    out: list[str] = []
    i, n = 0, len(pattern)
    while i < n:
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def matches_any(path: str, patterns) -> str | None:
    """The first pattern matching ``path``, or ``None``."""
    for pattern in patterns:
        if glob_to_re(pattern).match(path):
            return pattern
    return None
