"""The armed scope: path globs, the paths a ticket may write, and where a path falls.

One module answers "may this ticket touch this path?" for every caller: the guard (each write),
``h commit`` (each listed file), G0-scope (the branch diff), the AC trace and the audit (where the
tagged tests may live) and the fleet (scope overlap between workers). Each caller words its own
refusal; the order of the rule lives here only.

It imports nothing from the harness, so the guard, a hook on every write, stays light.
"""

from __future__ import annotations

import re
from typing import NamedTuple

#: ``in_review`` is the PR-review correction batch: still the ticket's code and scope.
ARMED_STATUSES = frozenset({"in_progress", "in_review"})

#: Where a path falls, most restrictive first. ``classify`` checks them in this order.
FOUNDATION = "foundation"      # Tier A: denied to write tools in every session
HARNESS = "harness"            # Tier B: denied while a ticket is armed
EVIDENCE = "evidence"          # writable during a run, never in a feature commit
IN_SCOPE = "in_scope"          # allowed_paths or an amendment
OUT_OF_SCOPE = "out_of_scope"


class Placement(NamedTuple):
    """Where a path falls, and the pattern that put it there (``None`` when out of scope)."""

    kind: str
    matched: str | None


# ── globs ────────────────────────────────────────────────────────────────────────────────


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


# "Can glob X reach glob Y?" is answered here, for both callers, with the bias each needs:
# reaches_deny under-reports (an early refusal of an amendment; the guard re-checks every write),
# may_overlap over-reports (a false alarm between two fleet workers costs one look, a missed
# overlap a conflicted rebase).

_WILD = re.compile(r"[*?\[]")


def may_overlap(first: str, second: str) -> bool:
    """Whether one file can be in both globs. Over-reports two wildcards under one folder on
    purpose."""
    a, b = (g + "**" if g.endswith("/") else g for g in (first.strip(), second.strip()))
    if a == b or glob_to_re(a).match(b) or glob_to_re(b).match(a):
        return True
    if _WILD.search(a) and _WILD.search(b):
        pa, pb = _WILD.split(a, maxsplit=1)[0], _WILD.split(b, maxsplit=1)[0]
        return pa.startswith(pb) or pb.startswith(pa)
    return False


def samples_for(pattern: str) -> tuple[str, ...]:
    """Concrete paths that ``pattern`` matches, used to test amendment globs against it.

    Asking "could glob X reach glob Y?" exactly is hard; testing X against a few concrete
    members of Y catches ``**``, ``*.md`` and ``docs/**``. It is an early refusal only: the
    guard re-checks the denylist on every write, before any amendment, so a glob that slips
    past here still cannot write a denied path.
    """
    base = pattern.strip()
    if base.endswith("/"):
        base += "**"
    out = []
    for filler in ("x", "x.md", "x.py"):
        sample = base.replace("**/", "").replace("**", filler).replace("*", filler).replace("?", "x")
        if glob_to_re(pattern).match(sample):
            out.append(sample)
    return tuple(dict.fromkeys(out))


def reaches_deny(pattern: str, deny) -> str | None:
    """A denied path (or pattern) that glob ``pattern`` would grant, or ``None``."""
    compiled = glob_to_re(pattern)
    for denied in deny:
        for sample in samples_for(denied):
            if compiled.match(sample):
                return sample
    return matches_any(pattern, deny)


# ── the scope ────────────────────────────────────────────────────────────────────────────


def is_armed(state: dict | None) -> bool:
    return state is not None and state.get("status") in ARMED_STATUSES


def globs(state: dict | None) -> list[str]:
    """The ticket's effective scope: its ``allowed_paths`` plus every amendment glob."""
    state = state or {}
    return [*state.get("allowed_paths", []), *(a.get("glob", "") for a in state.get("amendments", []))]


def classify(cfg, state: dict | None, path: str) -> Placement:
    """Where repo-relative ``path`` falls for ``state``'s ticket. Deny wins: the foundation and the
    harness are checked before the evidence files and the scope, so no scope can reach them.

    Whether a kind is allowed is the caller's policy: the guard lets a run write evidence, and
    ``h commit`` refuses to commit it.
    """
    for kind, patterns in ((FOUNDATION, cfg.foundation), (HARNESS, cfg.harness),
                           (EVIDENCE, cfg.always_allow), (IN_SCOPE, globs(state))):
        matched = matches_any(path, patterns)
        if matched is not None:
            return Placement(kind, matched)
    return Placement(OUT_OF_SCOPE, None)
