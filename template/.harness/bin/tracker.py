"""Where tickets are mirrored, per ``[tracker] kind``: ``local``/``none`` (the ticket file is the
record) · ``github`` (``gh``) · ``linear-mcp`` (no CLI: the block is printed for the MCP).

``ticket`` validates the format and calls this port to show a ticket and to mirror its spec.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path


class TrackerError(ValueError):
    """``[tracker]`` is not usable as written, or an ID cannot be mapped to the tracker. Exit 2."""


#: local and none: the ticket file is the record · github: gh · linear-mcp: printed for the MCP
TRACKER_KINDS = ("local", "github", "linear-mcp", "none")
#: Tracker kinds whose record is the ticket file itself.
FILE_IS_RECORD = ("local", "none")


def settings(cfg) -> dict:
    """``[tracker]``, checked: ``kind`` (one of TRACKER_KINDS) and ``dir``. ``h config`` runs this
    (``cycle.section_errors``); a bad value raises ``TrackerError``."""
    raw = cfg.raw.get("tracker", {})
    if not isinstance(raw, dict):
        raise TrackerError("[tracker] must be a table")
    kind, folder = raw.get("kind", "local"), raw.get("dir", "work/tickets")
    if kind not in TRACKER_KINDS:
        raise TrackerError(f"tracker.kind must be one of {list(TRACKER_KINDS)}, got {kind!r}")
    if not isinstance(folder, str) or not folder.strip():
        raise TrackerError("tracker.dir must be a non-empty path")
    return {"kind": kind, "dir": folder}


def issue_number(ticket: str) -> str:
    digits = re.findall(r"\d+", ticket)
    if not digits:
        raise TrackerError(f"{ticket!r} has no number to map to a GitHub issue")
    return digits[-1]


def _gh(*args: str, stdin: str | None = None) -> tuple[int, str]:
    if shutil.which("gh") is None:
        return 2, "gh is not installed"
    proc = subprocess.run(["gh", *args], input=stdin or "", capture_output=True, text=True, check=False)  # noqa: S603,S607
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def show(kind: str, ticket: str, path: Path, shown_as: str) -> int:
    """Print the ticket: the working copy at ``path`` when the kind keeps none elsewhere or it
    exists, else the tracker's record. ``shown_as`` is how messages name ``path``."""
    if kind in FILE_IS_RECORD or path.is_file():
        if not path.is_file():
            print(f"h ticket: no ticket file at {shown_as}", file=sys.stderr)
            return 2
        print(path.read_text(encoding="utf-8"), end="")
        return 0
    if kind == "github":
        rc, out = _gh("issue", "view", issue_number(ticket), "--json", "title,body,labels,state,url")
        print(out, end="" if rc == 0 else "\n", file=sys.stdout if rc == 0 else sys.stderr)
        return 0 if rc == 0 else 2
    print(f"h ticket: tracker kind {kind!r} has no CLI adapter; read {ticket} through its MCP "
          f"(working copy goes to {shown_as})", file=sys.stderr)
    return 2


def mirror(kind: str, ticket: str, body: str) -> int:
    """Mirror the approved spec ``body`` to the tracker: nothing for a kind whose record is the
    file, one issue comment on GitHub, the block printed for an MCP."""
    if kind in FILE_IS_RECORD:
        print(f"{ticket}: tracker kind {kind!r}, the working copy is the record; nothing to mirror")
        return 0
    if kind == "github":
        rc, out = _gh("issue", "comment", issue_number(ticket), "--body-file", "-", stdin=body)
        print(out.strip() or f"{ticket}: mirrored to GitHub")
        return 0 if rc == 0 else 2
    print(f"{ticket}: tracker kind {kind!r} has no CLI adapter. Post this through its MCP:\n\n{body}")
    return 0
