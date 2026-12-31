"""Refuse to start a run when the environment is wrong, before any tokens are spent.

The expensive failure is success-shaped: with the test database down, unit tests pass, every
integration test errors, and a run that ignored it would report green over zero verified ACs.
So the config is validated first; then the worktree must be clean (evidence files and the signal
store excepted) and an armed ticket must resolve to its state and handoff; then every
``[preflight].checks`` command must exit 0.
All checks run and are all reported; the exit is non-zero if any failed.

Optional tools degrade loudly, never silently: a configured worktree tool or reviewer CLI that is
not installed is reported as a warning naming the fallback. So is a tracked file that
``.gitignore`` covers: every test run dirties it.

The workspace trust check is a warning too, and read-only (``sessions.py``'s
``headless_trust_warning``): until a human has accepted Claude Code's trust dialog for this
checkout, a headless ``claude -p`` ignores the project's ``permissions.allow``. ``h cycle`` works
around it with ``--settings``; any other headless invocation needs the same flag or a one-time
interactive ``claude`` in the checkout.

An installed ``codex`` that a review runs is asked its version (``codex --version``): below
``CODEX_MIN_VERSION`` it is a failure, since an older Codex refuses every read under a managed
``approval_policy = "on-request"`` and the review would block only at the end of the ticket
(defect #184, ADR-0008). A version that cannot be read fails too.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from core.records import config
from core.tools import globs
from core.records import handoff
from core.tools import proc
from commands.review import review
from core.ports import sessions
from core.records import state as state_mod

REQUIRED_TOOLS = ("git", "python3")
CODEX_MIN_VERSION = (0, 180, 0)  # the first Codex seen reading under an on-request policy (#184)
CODEX_VERSION_TIMEOUT = 10  # seconds for `codex --version`
_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def _codex_version(program: str, purpose: str, lines: list[str]) -> bool:
    """Fail an installed codex older than ``CODEX_MIN_VERSION``, or whose version cannot be read."""
    minimum = ".".join(map(str, CODEX_MIN_VERSION))
    res = proc.run([program, "--version"], timeout=CODEX_VERSION_TIMEOUT, input="")
    match = _VERSION_RE.search(res.out) if res.rc == 0 else None
    if match is None:
        first = (res.out.strip().splitlines() or ["no output"])[0]
        lines.append(f"  FAIL could not read the codex version (rc={res.rc}): {first}: "
                     f"{purpose} need(s) codex >= {minimum}")
        return False
    version = tuple(int(part) for part in match.groups())
    found = ".".join(map(str, version))
    if version < CODEX_MIN_VERSION:
        lines.append(f"  FAIL codex {found} is older than {minimum}, the first that can read under an "
                     f"on-request approval policy: {purpose} will block; upgrade codex")
        return False
    lines.append(f"  ok   codex {found} (>= {minimum}, for {purpose})")
    return True


def _trust(cfg, lines: list[str]) -> None:
    """Warn, never fail: an untrusted workspace drops the project's allow rules in headless runs."""
    warning = sessions.agent().headless_trust_warning(cfg.root)
    if warning:
        lines.append(warning)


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
        if path != store and not globs.matches_any(path, cfg.always_allow):
            dirty.append(path)
    if dirty:
        shown = ", ".join(dirty[:5]) + (f" (+{len(dirty) - 5} more)" if len(dirty) > 5 else "")
        lines.append(f"  FAIL worktree is dirty: commit or stash first: {shown}")
        return False
    lines.append("  ok   worktree clean (evidence files and the signal store exempt)")
    return True


def _tracked_ignored(cfg, lines: list[str], shown: int = 5) -> None:
    """Warn, never fail: a tracked file ``.gitignore`` covers (say ``__pycache__``) dirties every test run.

    Install warns once; this catches one committed later. The fix is a chore ticket that untracks it.
    """
    rc, out = proc.git(cfg.root, "ls-files", "-ci", "--exclude-standard")
    files = [line for line in out.splitlines() if line.strip()] if rc == 0 else []
    if files:
        more = f" (+{len(files) - shown} more)" if len(files) > shown else ""
        lines.append(f"  warn {len(files)} tracked file(s) are ignored by .gitignore and get dirtied by test runs; "
                     f"untrack them in a chore ticket (`git rm --cached`): {', '.join(files[:shown])}{more}")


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
    path = handoff.path(cfg, st)
    if path and not path.is_file():
        lines.append(f"  FAIL active ticket {ticket}: its handoff {st['handoff']} does not exist")
        return False
    lines.append(f"  ok   active ticket {ticket} ({st.get('status')})")
    return True


def run(cfg, section_errors: list[str]) -> tuple[bool, list[str]]:
    """``section_errors``: each config section's own check, from ``configcmd.section_errors`` (the caller
    collects them: ``configcmd`` sits beside the fleet's own parser)."""
    lines, ok = [], True
    for error in section_errors:
        ok = False
        lines.append(f"  FAIL config: {error}")
    for warning in config.check(cfg):
        lines.append(f"  warn {warning}")
    for tool in REQUIRED_TOOLS:
        if shutil.which(tool) is None:
            ok = False
            lines.append(f"  FAIL {tool} is not installed")
    configured, used = config.worktree_tool(cfg)
    if configured != used:
        lines.append(f"  warn worktree.tool {configured!r} is not installed: parallel work falls back to `git worktree`")
    try:
        needed = review.executables(cfg)
    except (config.ConfigError, OSError, KeyError):
        needed = []  # a bad [review] is already a FAIL above
    for program, purpose in needed:
        if shutil.which(program) is None:
            lines.append(f"  warn {program!r} is not installed: {purpose} will block the cross-family review")
        elif Path(program).name == "codex":
            ok = _codex_version(program, purpose, lines) and ok

    _trust(cfg, lines)
    ok = _worktree(cfg, lines) and ok
    _tracked_ignored(cfg, lines)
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


def main(cfg, argv: list[str], section_errors: list[str]) -> int:
    ok, lines = run(cfg, section_errors)
    print("==> Preflight")
    print("\n".join(lines) if lines else "  (no checks configured)")
    print("PREFLIGHT OK" if ok else "PREFLIGHT FAILED: fix the items above before starting a run")
    return 0 if ok else 1
