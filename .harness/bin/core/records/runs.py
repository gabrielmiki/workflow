"""The harness's run records: a marker under ``.harness/run/running/`` while a gate or an
``h quiet`` command runs, and the full output of each run under ``.harness/run/logs/``.

The fleet watcher reads the markers through :func:`alive` (a worker inside a long gate is not
silent); :func:`report` prints the lines a decision needs and keeps the rest on disk.
"""

from __future__ import annotations

import datetime
import json
import os
import re
from pathlib import Path

from core.tools import clock
from core.tools import proc

#: What :func:`report` prints of a run: the failure lines (capped) and the last lines.
MAX_CAUSE_LINES = 30
TAIL_LINES = 5

#: Lines that name a cause in common tools' output. ``[quiet] cause_patterns`` adds more.
DEFAULT_CAUSES = (
    r"^(FAILED|ERROR)\b",                    # pytest summary lines
    r"^E\s{2,}\w*(Error|Exception)",          # pytest assertion detail
    r"^\S+:\d+(:\d+)?: (error|warning|[A-Z]+\d+)",  # file:line[:col]: … (compilers, linters)
    r"\b\w*(Error|Exception): ",               # a traceback's last line
    r"^--- FAIL\b|^FAIL\b",                   # go test, jest
    r"^\s*(✕|✗|×) ",                          # js runners
    r"^error(\[\w+\])?: ",                     # rustc, make, just
)


def _dir(cfg, root: Path | str | None = None) -> Path:
    """While a command runs through ``h quiet`` or ``h gate``, a marker here says so.

    ``root``: the same place in another checkout of the same layout (a fleet slot).
    """
    folder = cfg.run_dir if root is None else Path(root) / cfg.run_dir.relative_to(cfg.root)
    return folder / "running"


def alive(cfg, root: Path | str | None = None) -> list[dict]:
    """The runs still alive under :func:`_dir`, oldest first: ``[{name, started}]``.

    A killed run leaves its marker behind, and a marker may be half written: both are skipped.
    """
    found = []
    for marker in _dir(cfg, root).glob("*.json"):
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
            started, pid, name = clock.parse(data["started"]), int(data["pid"]), str(data["name"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if proc.pid_alive(pid):
            found.append({"name": name, "started": started})
    return sorted(found, key=lambda run: run["started"])


class running:
    """``with runs.running(cfg, name) as run: ...; run.rc = rc``: a marker while the command runs,
    then ``run.minutes``.

    The fleet watcher reads the markers, so a worker inside a long gate (an idle prompt, a
    background shell, no transcript line) is not reported as silent. What a long run means is
    the caller's (``gate.record_slow_run``). It never changes a run's outcome and never raises.
    """

    def __init__(self, cfg, name: str):
        self.cfg, self.name, self.rc, self.minutes = cfg, name, None, None
        self.started = datetime.datetime.now(datetime.UTC)
        self.marker = _dir(cfg) / f"{os.getpid()}-{id(self)}.json"

    def __enter__(self):
        try:
            self.marker.parent.mkdir(parents=True, exist_ok=True)
            self.marker.write_text(json.dumps({"name": self.name, "pid": os.getpid(),
                                               "started": self.started.isoformat(timespec="seconds")}))
        except OSError:
            pass
        return self

    def __exit__(self, *exc):
        self.marker.unlink(missing_ok=True)
        self.minutes = int((datetime.datetime.now(datetime.UTC) - self.started).total_seconds() // 60)
        return False


def log_dir(cfg) -> Path:
    return cfg.run_dir / "logs"


def _causes(cfg) -> list[re.Pattern]:
    extra = ((cfg.raw.get("quiet") or {}).get("cause_patterns") or []) if cfg is not None else []
    return [re.compile(p) for p in (*DEFAULT_CAUSES, *extra)]


def save_log(cfg, label: str, output: str) -> Path:
    """Write the full output to ``.harness/run/logs/<stamp>-<label>.log``; return the path."""
    folder = log_dir(cfg)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%dT%H%M%S%f")
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", label).strip("-") or "cmd"
    path = folder / f"{stamp}-{slug}.log"
    path.write_text(output, encoding="utf-8")
    return path


def report(cfg, label: str, rc: int, output: str, command: str | None = None) -> str:
    """The lines a decision needs: rc and the log path, the cause lines on failure, the tail.

    The full output goes to disk, never into the conversation. The exit code is the caller's
    to return unchanged: this only formats.
    """
    try:
        where = save_log(cfg, label, output)
        head = f"==> {label}: rc={rc} · full log: {where.relative_to(cfg.root).as_posix()}"
    except OSError:
        head = f"==> {label}: rc={rc} · (log not written)"
    if command:
        head += f"  ({command})"
    out = [head]
    lines = output.splitlines()
    if rc != 0:
        patterns = _causes(cfg)
        causes = [line for line in lines if any(p.search(line) for p in patterns)]
        out += causes[:MAX_CAUSE_LINES]
        if len(causes) > MAX_CAUSE_LINES:
            out.append(f"… {len(causes) - MAX_CAUSE_LINES} more failure lines in the log")
    tail = [line for line in lines[-TAIL_LINES:] if line.strip()]
    if tail:
        out += ["--- tail ---", *tail]
    return "\n".join(out)
