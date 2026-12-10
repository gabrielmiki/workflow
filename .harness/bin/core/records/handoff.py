"""The handoff: the per-ticket document a human reads, and where its sections are.

The ticket state names it (``handoff``, relative to the checkout or absolute). This module is the
one place that turns that name into a path, reads sections out of it and adds to them:

* :func:`path` resolves it (:func:`resolve`, a bare name), in this checkout or in another one of
  the same layout (a fleet slot).
* :func:`add` appends an entry at the end of a ``## `` section. A missing section opens just
  before ``## Post-mortem``, which stays the last section; the file is replaced atomically and
  keeps its mode.
* :func:`sections` gives named sections' lines, heading included, for the context hook's resume.
* :func:`mutants_dir`: a ticket's saved mutants live in ``mutants/`` beside its handoff.

Imports nothing from the harness, so the hooks that use it stay light.
"""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path

POST_MORTEM = "## Post-mortem"


def path(cfg, st: dict, root: Path | None = None) -> Path | None:
    """Where the state's handoff is, or None when it names none. Whether it exists is the caller's
    question. A relative name is under ``root`` (default: this checkout)."""
    return resolve(cfg, (st or {}).get("handoff"), root)


def resolve(cfg, name: str | None, root: Path | None = None) -> Path | None:
    """A handoff name (as the state records it) as a path; None for no name."""
    if not name:
        return None
    return Path(root or cfg.root) / name  # an absolute name stays as it is


def mutants_dir(handoff: Path) -> Path:
    return handoff.parent / "mutants"


def _heading_at(lines: list[str], heading: str) -> int | None:
    return next((i for i, line in enumerate(lines) if line.strip() == heading), None)


def _section_end(lines: list[str], start: int) -> int:
    return next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))


def sections(handoff: Path | None, names: tuple[str, ...]) -> list[str]:
    """The lines of each named section (``## <name>`` up to the next ``## ``), in ``names`` order;
    an absent section or an unreadable file gives nothing."""
    try:
        lines = handoff.read_text(encoding="utf-8").splitlines() if handoff else []
    except OSError:
        return []
    out: list[str] = []
    for name in names:
        start = _heading_at(lines, f"## {name}")
        if start is not None:
            out += lines[start:_section_end(lines, start)]
    return out


def add(handoff: Path, heading: str, entry: str) -> None:
    """Append ``entry`` (its own lines; a leading blank line separates it) at the end of the
    ``heading`` section, opening the section before the Post-mortem (or at the end) if needed."""
    lines = handoff.read_text(encoding="utf-8").split("\n")
    new = entry.rstrip("\n").split("\n")
    start = _heading_at(lines, heading)
    if start is None:
        at = _heading_at(lines, POST_MORTEM)
        at = len(lines) if at is None else at
        before = _trim(lines[:at])
        lines = before + ([""] if before else []) + [heading, *new, ""] + lines[at:]
    else:
        end = _section_end(lines, start)
        lines = _trim(lines[:end]) + new + ([""] if end < len(lines) else []) + lines[end:]
    text = "\n".join(lines)
    _replace(handoff, text if text.endswith("\n") else text + "\n")


def _trim(lines: list[str]) -> list[str]:
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines


def _replace(handoff: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=handoff.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp, stat.S_IMODE(handoff.stat().st_mode))  # mkstemp makes it 0600
        os.replace(tmp, handoff)  # atomic: a crash never truncates the handoff
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
