"""Production commits: the commits on a ticket's branch that can change what a gate measured.

A gate run older than the branch's last production commit is stale. The run audit asks this at
close and ``h gate full`` (G2) asks it before it runs; neither works the rule out on its own.

A path is production unless it is a test (``[paths] test_globs``), harness or foundation
(``always_allow``, ``deny_all``: G0-scope keeps those out of a feature commit), or listed in
``[audit] non_production`` (default: Markdown and ``docs/``). Commits are dated by author date,
which a rebase keeps. The caller reads the commits (``proc.commits``); this module only
judges them.
"""

from __future__ import annotations

import datetime

from core.tools import globs

DEFAULT_NON_PRODUCTION = ("**/*.md", "docs/**")


def non_production(cfg) -> list[str]:
    return list((cfg.raw.get("audit") or {}).get("non_production", DEFAULT_NON_PRODUCTION))


def is_production(cfg, path: str) -> bool:
    test_globs = (cfg.raw.get("paths") or {}).get("test_globs", [])
    return not (globs.matches_any(path, test_globs) or globs.matches_any(path, cfg.always_allow)
                or globs.matches_any(path, cfg.deny_all) or globs.matches_any(path, non_production(cfg)))


def last_commit(cfg, commits) -> datetime.datetime | None:
    """When the last of ``commits`` (``proc.commits``) that touches production code was authored,
    or ``None`` when none does."""
    return max((at for at, files in commits if any(is_production(cfg, f) for f in files)), default=None)
