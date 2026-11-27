"""What must never be published: credential shapes, and the project's personal-data patterns.

One scanner for every place the harness publishes or pushes text: review comments, lens and
arbiter output, dispositions and questions (``review``), and a ticket's signals and handoff before
a signals branch is pushed (``h fleet scan``). It names the kind of hit and where, never the value.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

#: Credential shapes that must never reach a comment. Deliberately narrow and literal; people's
#: data is the project's ``[review] scan_patterns``.
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("API secret key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("service-account JSON", re.compile(r"\"type\"\s*:\s*\"service_account\"")),
)


def patterns(cfg) -> list[tuple[str, re.Pattern[str]]]:
    """The credential shapes, then ``[review] scan_patterns`` by name, each as ``(label, regex)``."""
    configured = (cfg.raw.get("review") or {}).get("scan_patterns") or {}
    return [*SECRET_PATTERNS,
            *((f"personal data ({name})", re.compile(rx)) for name, rx in sorted(configured.items()))]


def find(cfg, text: str) -> list[str]:
    """The kind of each hit in ``text``, in pattern order. Never the value."""
    return [label for label, rx in patterns(cfg) if rx.search(text)]


def find_in_file(cfg, path: Path, keep: Callable[[str], bool] | None = None) -> list[str]:
    """``<file name>:<line>: <kind>`` for each hit in ``path``, over the lines ``keep`` accepts.

    A missing file has no hits. Undecodable bytes are replaced, so a half-written store still scans.
    """
    if not path.is_file():
        return []
    found = []
    compiled = patterns(cfg)
    for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if keep is None or keep(line):
            found += [f"{path.name}:{number}: {label}" for label, rx in compiled if rx.search(line)]
    return found
