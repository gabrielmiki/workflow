"""Small shared helpers: run a configured shell command, fill placeholders, quote paths.

Config commands are shell strings on purpose ("cd backend && uv run pytest …"): the project
owns them, the harness only fills placeholders and runs them from the repo root.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import clock

#: Kept per failing check in a signal: enough to name the error, not a log dump.
DETAIL_CHARS = 300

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


def fill(template: str, **values: str) -> str:
    """Replace ``{name}`` for the given names only.

    Not ``str.format``: shell commands contain braces of their own (``awk '{print $1}'``,
    ``${VAR}``) that must pass through untouched.
    """
    out = template
    for name, value in values.items():
        out = out.replace("{" + name + "}", value)
    return out


def quote(paths) -> str:
    return " ".join(shlex.quote(str(p)) for p in paths)


def sh(command: str, cwd: Path, timeout: float | None = None, env: dict | None = None) -> tuple[int, str]:
    """Run ``command`` through the shell. Returns ``(rc, stdout+stderr)``; never raises on rc.
    ``env`` adds variables to the inherited environment."""
    import os

    full_env = {**os.environ, **env} if env else None
    try:
        proc = subprocess.run(  # noqa: S602 — the command comes from the project's own config
            command, shell=True, cwd=cwd, capture_output=True, text=True, check=False, timeout=timeout,
            env=full_env,
        )
    except subprocess.TimeoutExpired as exc:
        return 124, f"timed out after {timeout}s: {exc}"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


#: A run this long leaves a ``gate_run`` signal, so a scorecard can tell a gate from an
#: unexplained silence. Shorter runs (one test file, a linter) explain no silence.
GATE_RUN_MINUTES = 10


def running_dir(cfg, root: Path | str | None = None) -> Path:
    """While a command runs through ``h quiet`` or ``h gate``, a marker here says so.

    ``root``: the same place in another checkout of the same layout (a fleet slot).
    """
    folder = cfg.run_dir if root is None else Path(root) / cfg.run_dir.relative_to(cfg.root)
    return folder / "running"


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def runs(cfg, root: Path | str | None = None) -> list[dict]:
    """The runs still alive under :func:`running_dir`, oldest first: ``[{name, started}]``.

    A killed run leaves its marker behind, and a marker may be half written: both are skipped.
    """
    found = []
    for marker in running_dir(cfg, root).glob("*.json"):
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
            started, pid, name = clock.parse(data["started"]), int(data["pid"]), str(data["name"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if pid_alive(pid):
            found.append({"name": name, "started": started})
    return sorted(found, key=lambda run: run["started"])


class running:
    """``with proc.running(cfg, name) as run: ...; run.rc = rc``: a marker while the command runs.

    The fleet watcher reads the markers, so a worker inside a long gate (an idle prompt, a
    background shell, no transcript line) is not reported as silent. A run of
    :data:`GATE_RUN_MINUTES` or more under an armed ticket leaves a ``gate_run`` signal.
    Telemetry: it never changes a run's outcome and never raises.
    """

    def __init__(self, cfg, name: str):
        import datetime
        import os

        self.cfg, self.name, self.rc = cfg, name, None
        self.started = datetime.datetime.now(datetime.UTC)
        self.marker = running_dir(cfg) / f"{os.getpid()}-{id(self)}.json"

    def __enter__(self):
        import json
        import os

        try:
            self.marker.parent.mkdir(parents=True, exist_ok=True)
            self.marker.write_text(json.dumps({"name": self.name, "pid": os.getpid(),
                                               "started": self.started.isoformat(timespec="seconds")}))
        except OSError:
            pass
        return self

    def __exit__(self, *exc):
        import datetime

        self.marker.unlink(missing_ok=True)
        minutes = int((datetime.datetime.now(datetime.UTC) - self.started).total_seconds() // 60)
        if minutes >= GATE_RUN_MINUTES:
            try:
                import signals
                import state as state_mod

                ticket = state_mod.active_ticket(self.cfg)
                if ticket:
                    signals.emit(self.cfg, "gate_run", ticket, detail={
                        "name": self.name, "rc": self.rc, "minutes": minutes,
                        "started": self.started.isoformat(timespec="seconds")})
            except Exception:  # noqa: S110 — telemetry never decides a gate
                pass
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


def read_input(path: Path | str) -> str:
    """A ``--file``-style value; ``-`` is stdin, so an armed run needs no file to write."""
    return sys.stdin.read() if str(path) == "-" else Path(path).read_text(encoding="utf-8")


def git(cwd: Path, *args: str) -> tuple[int, str]:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)  # noqa: S603,S607
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def default_base(cfg) -> str:
    """What a ticket branch is compared with: ``origin/<default branch>`` when the remote branch
    exists here, else the local default branch."""
    branch = cfg.default_branch
    remote = f"origin/{branch}"
    rc, _ = git(cfg.root, "rev-parse", "--verify", "--quiet", remote)
    return remote if rc == 0 else branch


def head(cwd: Path) -> str | None:
    """The commit checked out in ``cwd``, or ``None`` outside a git checkout (or before a commit)."""
    rc, out = git(cwd, "rev-parse", "--verify", "--quiet", "HEAD")
    return out.strip() if rc == 0 and out.strip() else None


def rel(cfg, raw: str) -> str | None:
    """Repo-relative POSIX path, or ``None`` if ``raw`` escapes the repository."""
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = cfg.root / candidate
    try:
        return candidate.resolve().relative_to(cfg.root.resolve()).as_posix()
    except (ValueError, OSError):
        return None


def entries(raw, where: str) -> list[dict]:
    """Normalise a gate list: each entry is a string or ``{run, when, cold, cause}``."""
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        raise ValueError(f"{where} must be a command string or a list")
    out = []
    for item in raw:
        if isinstance(item, str):
            out.append({"run": item, "when": [], "cold": "", "cause": ""})
        elif isinstance(item, dict) and isinstance(item.get("run"), str):
            out.append({"run": item["run"], "when": list(item.get("when", [])), "cold": item.get("cold", ""),
                        "cause": item.get("cause", "")})
        else:
            raise ValueError(f"{where}: each entry is a string or a table with 'run'")
    return out
