"""Small shared tools: run an outside program, a configured shell command or git, fill
placeholders, quote paths.

:func:`run` is the one place the harness starts an outside program (``tools/module_view.py``
checks it): a port names the program and its arguments, ``proc`` runs it.

Config commands are shell strings on purpose ("cd backend && uv run pytest …"): the project
owns them, the harness only fills placeholders and runs them from the repo root.
"""

from __future__ import annotations

import datetime
import os
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from core.tools import clock

#: Kept per failing check in a signal: enough to name the error, not a log dump.
DETAIL_CHARS = 300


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


@dataclass(frozen=True)
class Run:
    """What a finished outside program left: its exit code and output, and whether it timed out
    or could not start. Then ``rc`` is 124 or 127, as a shell reports them, but the flags are the
    answer: a program may exit 124 or 127 itself."""

    rc: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    missing: bool = False

    @property
    def out(self) -> str:
        return self.stdout + self.stderr


def run(argv, *, cwd: Path | str | None = None, timeout: float | None = None, input: str | None = None,
        env: dict | None = None, clean_env: dict | None = None, capture: bool = True) -> Run:
    """Start ``argv`` (no shell) and wait for it; never raises on rc, a timeout or a missing program.

    The one place the harness starts an outside program. ``env`` adds variables to the inherited
    environment; ``clean_env`` replaces it (a reviewer must not inherit credentials); not both.
    ``input`` is sent on stdin, ``None`` inherits it. ``capture=False`` lets the output reach the
    terminal.
    """
    if env is not None and clean_env is not None:
        raise ValueError("proc.run: give env (adds) or clean_env (replaces), not both")
    full_env = clean_env if clean_env is not None else ({**os.environ, **env} if env else None)
    try:
        res = subprocess.run([str(a) for a in argv], cwd=cwd, input=input, capture_output=capture,  # noqa: S603
                             text=True, check=False, timeout=timeout, env=full_env)
    except subprocess.TimeoutExpired as exc:
        return Run(124, stderr=f"timed out after {timeout}s: {exc}", timed_out=True)
    except OSError as exc:
        return Run(127, stderr=f"cannot run {str(argv[0])!r}: {exc}", missing=True)
    return Run(res.returncode, res.stdout or "", res.stderr or "")


def sh(command: str, cwd: Path, timeout: float | None = None, env: dict | None = None) -> tuple[int, str]:
    """Run ``command`` through the shell (``/bin/sh -c``, what ``shell=True`` runs). Returns
    ``(rc, stdout+stderr)``; never raises on rc. ``env`` adds variables to the inherited
    environment."""
    r = run(["/bin/sh", "-c", command], cwd=cwd, timeout=timeout, env=env)
    return r.rc, r.out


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


def read_input(path: Path | str) -> str:
    """A ``--file``-style value; ``-`` is stdin, so an armed run needs no file to write."""
    return sys.stdin.read() if str(path) == "-" else Path(path).read_text(encoding="utf-8")


def git(cwd: Path, *args: str, timeout: float | None = None) -> tuple[int, str]:
    r = run(["git", *args], cwd=cwd, timeout=timeout)
    return r.rc, r.out


class GitError(RuntimeError):
    """A git query failed."""


def commits(cwd: Path, base: str) -> list[tuple[datetime.datetime, list[str]]]:
    """``(author date, files)`` per commit in ``base..HEAD``. Author dates survive a rebase."""
    rc, out = git(cwd, "log", "--format=%x01%aI", "--name-only", f"{base}..HEAD")
    if rc != 0:
        raise GitError(f"git log {base}..HEAD failed: {out.strip()[-200:]}")
    result = []
    for chunk in out.split("\x01")[1:]:
        lines = [line for line in chunk.splitlines() if line.strip()]
        if lines:
            result.append((clock.parse(lines[0]), lines[1:]))
    return result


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
