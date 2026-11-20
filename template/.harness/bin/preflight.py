"""Refuse to start a run when the environment is wrong, before any tokens are spent.

The expensive failure is success-shaped: with the test database down, unit tests pass, every
integration test errors, and a run that ignored it would report green over zero verified ACs.
So the config is validated first, then every ``[preflight].checks`` command must exit 0.
All checks run and are all reported; the exit is non-zero if any failed.

Optional tools degrade loudly, never silently: a configured worktree tool or reviewer CLI that is
not installed is reported as a warning naming the fallback.
"""

from __future__ import annotations

import shlex
import shutil

import config
import proc

REQUIRED_TOOLS = ("git", "python3")


def _first_word(command: str) -> str | None:
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    return words[0] if words else None


def run(cfg) -> tuple[bool, list[str]]:
    lines, ok = [], True
    for warning in config.check(cfg):
        lines.append(f"  warn {warning}")
    for tool in REQUIRED_TOOLS:
        if shutil.which(tool) is None:
            ok = False
            lines.append(f"  FAIL {tool} is not installed")
    worktree = (cfg.raw.get("worktree") or {}).get("tool")
    if worktree and worktree != "git" and shutil.which(worktree) is None:
        lines.append(f"  warn worktree.tool {worktree!r} is not installed: parallel work falls back to `git worktree`")
    review = (cfg.raw.get("review") or {}).get("command")
    if review:
        exe = _first_word(review)
        if exe and shutil.which(exe) is None:
            lines.append(f"  warn review CLI {exe!r} is not installed: the cross-family review will be blocked")

    checks = (cfg.raw.get("preflight") or {}).get("checks", [])
    for command in checks:
        rc, out = proc.sh(command, cfg.root, timeout=60)
        if rc == 0:
            lines.append(f"  ok   {command}")
        else:
            ok = False
            tail = out.strip().splitlines()[-1:] or [""]
            lines.append(f"  FAIL {command}  (rc={rc}) {tail[0]}")
    return ok, lines


def main(cfg, argv: list[str]) -> int:
    ok, lines = run(cfg)
    print("==> Preflight")
    print("\n".join(lines) if lines else "  (no checks configured)")
    print("PREFLIGHT OK" if ok else "PREFLIGHT FAILED: fix the items above before starting a run")
    return 0 if ok else 1
