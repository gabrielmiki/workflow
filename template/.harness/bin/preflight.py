"""Refuse to start a run when the environment is wrong, before any tokens are spent.

The expensive failure is success-shaped: with the test database down, unit tests pass, every
integration test errors, and a run that ignored it would report green over zero verified ACs.
So the config is validated first; then the worktree must be clean (evidence files and the signal
store excepted) and an armed ticket must resolve to its state and handoff; then every
``[preflight].checks`` command must exit 0.
All checks run and are all reported; the exit is non-zero if any failed.

Optional tools degrade loudly, never silently: a configured worktree tool or reviewer CLI that is
not installed is reported as a warning naming the fallback.
"""

from __future__ import annotations

import shlex
import shutil

import config
import guard
import proc
import state as state_mod

REQUIRED_TOOLS = ("git", "python3")


def _first_word(command: str) -> str | None:
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    return words[0] if words else None


def _worktree(cfg, lines: list[str]) -> bool:
    """Clean, except evidence (``always_allow``) and the signal store: they ship in the chore PR."""
    rc, out = proc.git(cfg.root, "status", "--porcelain", "--untracked-files=all")
    if rc != 0:
        lines.append(f"  FAIL not a git work tree: {out.strip()}")
        return False
    store = cfg.signals_store.relative_to(cfg.root).as_posix()
    dirty = []
    for line in out.splitlines():
        path = line[3:].split(" -> ")[-1].strip('"')
        if path != store and not guard.matches_any(path, cfg.always_allow):
            dirty.append(path)
    if dirty:
        shown = ", ".join(dirty[:5]) + (f" (+{len(dirty) - 5} more)" if len(dirty) > 5 else "")
        lines.append(f"  FAIL worktree is dirty: commit or stash first: {shown}")
        return False
    lines.append("  ok   worktree clean (evidence files and the signal store exempt)")
    return True


def _active(cfg, lines: list[str]) -> bool:
    """An armed ticket must still have its state, and the handoff it names must exist."""
    ticket = state_mod.active_ticket(cfg)
    if not ticket:
        lines.append("  ok   no active ticket (a fresh run arms one)")
        return True
    try:
        st = state_mod.read(cfg, ticket)
    except state_mod.StateError as exc:
        lines.append(f"  FAIL active ticket {ticket}: unreadable state ({exc})")
        return False
    if st is None:
        lines.append(f"  FAIL active ticket {ticket} has no state file")
        return False
    handoff = st.get("handoff")
    if handoff and not (cfg.root / handoff).is_file():
        lines.append(f"  FAIL active ticket {ticket}: its handoff {handoff} does not exist")
        return False
    lines.append(f"  ok   active ticket {ticket} ({st.get('status')})")
    return True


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

    ok = _worktree(cfg, lines) and ok
    ok = _active(cfg, lines) and ok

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
