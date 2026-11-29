"""Production commits: the commits on a ticket's branch that can change what a gate measured.

A gate run older than the branch's last production commit is stale. The run audit asks this at
close and ``h gate full`` (G2) asks it before it runs; neither works the rule out on its own.

A path is production unless it is a test (``[paths] test_globs``), harness or foundation
(``always_allow``, ``deny_all``: G0-scope keeps those out of a feature commit), or listed in
``[audit] non_production`` (default: Markdown and ``docs/``). Commits are dated by author date,
which a rebase keeps.
"""

from __future__ import annotations

import datetime

import clock
import proc
import scope
import scopecheck

DEFAULT_NON_PRODUCTION = ("**/*.md", "docs/**")


class ProductionError(RuntimeError):
    """The branch's commits cannot be read."""


def non_production(cfg) -> list[str]:
    return list((cfg.raw.get("audit") or {}).get("non_production", DEFAULT_NON_PRODUCTION))


def is_production(cfg, path: str) -> bool:
    test_globs = (cfg.raw.get("paths") or {}).get("test_globs", [])
    return not (scope.matches_any(path, test_globs) or scope.matches_any(path, cfg.always_allow)
                or scope.matches_any(path, cfg.deny_all) or scope.matches_any(path, non_production(cfg)))


def _commits(cfg, base: str) -> list[tuple[datetime.datetime, list[str]]]:
    """``(author date, files)`` per commit on the branch."""
    rc, out = proc.git(cfg.root, "log", "--format=%x01%aI", "--name-only", f"{base}..HEAD")
    if rc != 0:
        raise ProductionError(f"git log {base}..HEAD failed: {out.strip()[-200:]}")
    result = []
    for chunk in out.split("\x01")[1:]:
        lines = [line for line in chunk.splitlines() if line.strip()]
        if lines:
            result.append((clock.parse(lines[0]), lines[1:]))
    return result


def last_commit(cfg, base: str | None = None) -> datetime.datetime | None:
    """When the branch's last production commit was authored, or ``None`` when it has none.
    ``base`` defaults to the branch's merge base with the default branch."""
    branch = _commits(cfg, base or scopecheck.default_base(cfg))
    return max((at for at, files in branch if any(is_production(cfg, f) for f in files)), default=None)
