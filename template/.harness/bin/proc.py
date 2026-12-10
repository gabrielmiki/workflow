"""Small shared tools: run a configured shell command or git, fill placeholders, quote paths.

Config commands are shell strings on purpose ("cd backend && uv run pytest …"): the project
owns them, the harness only fills placeholders and runs them from the repo root.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path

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
