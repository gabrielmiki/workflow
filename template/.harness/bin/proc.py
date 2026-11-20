"""Small shared helpers: run a configured shell command, fill placeholders, quote paths.

Config commands are shell strings on purpose ("cd backend && uv run pytest …"): the project
owns them, the harness only fills placeholders and runs them from the repo root.
"""

from __future__ import annotations

import shlex
import subprocess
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


def sh(command: str, cwd: Path, timeout: float | None = None) -> tuple[int, str]:
    """Run ``command`` through the shell. Returns ``(rc, stdout+stderr)``; never raises on rc."""
    try:
        proc = subprocess.run(  # noqa: S602 — the command comes from the project's own config
            command, shell=True, cwd=cwd, capture_output=True, text=True, check=False, timeout=timeout
        )
    except subprocess.TimeoutExpired as exc:
        return 124, f"timed out after {timeout}s: {exc}"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def git(cwd: Path, *args: str) -> tuple[int, str]:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)  # noqa: S603,S607
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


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
    """Normalise a gate list: each entry is a string or ``{run, when, cold}``."""
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        raise ValueError(f"{where} must be a command string or a list")
    out = []
    for item in raw:
        if isinstance(item, str):
            out.append({"run": item, "when": [], "cold": ""})
        elif isinstance(item, dict) and isinstance(item.get("run"), str):
            out.append({"run": item["run"], "when": list(item.get("when", [])), "cold": item.get("cold", "")})
        else:
            raise ValueError(f"{where}: each entry is a string or a table with 'run'")
    return out
