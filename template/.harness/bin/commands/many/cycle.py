"""The unattended wrapper around ``/ticket-run``. Deliberately thin.

The loop lives in one place, ``.claude/commands/ticket-run.md``. This only does what a slash
command cannot: refuse to start when the environment is wrong, cap wall-clock time and turns, and
turn an abort into a non-zero exit that a human or CI can see. Loop logic added here would drift
out of sync with the command.

    h cycle --preflight-only       the environment check, no tokens spent
    h cycle <ID>                   one full unattended run
    h cycle <ID> --dry-run         print the invocation, run nothing

Caps: ``--timeout`` (env ``CYCLE_TIMEOUT``, default 5400 s) and ``--max-turns`` (env ``MAX_TURNS``,
default 250). ``--permission-mode`` (env ``PERMISSION_MODE``) defaults to ``acceptEdits`` and never
accepts ``bypassPermissions``: the hooks must run, and the guard is what makes an unattended run
safe.

Exit 0 only when the ticket reached ``in_review``: an in-run abort also ends the agent with 0, so
the agent's exit code is not success. 124 = the timeout fired, 3 = ended without ``in_review``,
1 = preflight failed, 2 = usage, anything else = the agent's own exit code.

The agent's command line is ``sessions.py``'s (``headless``): for Claude Code, ``claude -p`` with
the project's ``.claude/settings.json`` passed explicitly with ``--settings``.
"""

from __future__ import annotations

import argparse
import os
import shlex
import sys

from commands.many import configcmd
from commands.run import preflight
from core.ports import sessions
from core.records import signals
from core.records import state as state_mod
from commands.review import status as status_mod

REFUSED_MODES = frozenset({"bypassPermissions"})


def _show(cfg, ticket: str) -> None:
    st = state_mod.read(cfg, ticket)
    if st is None:
        print(f"  (no state for {ticket}: the run stopped before /ticket-normalize armed it)", file=sys.stderr)
        return
    print(f"  status={st.get('status')} phase={st.get('phase')} reason={st.get('reason', '')}", file=sys.stderr)


def main(cfg, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="h cycle", description="unattended /ticket-run with caps")
    parser.add_argument("ticket", nargs="?")
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--timeout", type=int, default=int(os.environ.get("CYCLE_TIMEOUT", "5400")))
    parser.add_argument("--max-turns", type=int, default=int(os.environ.get("MAX_TURNS", "250")))
    parser.add_argument("--permission-mode", default=os.environ.get("PERMISSION_MODE", "acceptEdits"))
    try:
        args = parser.parse_args(argv)
    except (SystemExit, ValueError):
        return 2
    if args.permission_mode in REFUSED_MODES:
        print(f"h cycle: permission mode {args.permission_mode!r} is refused: it skips the hooks, "
              "and the guard is what makes an unattended run safe", file=sys.stderr)
        return 2
    if not args.preflight_only and not (args.ticket and cfg.is_ticket(args.ticket)):
        print("usage: h cycle <ID> [--dry-run] | h cycle --preflight-only", file=sys.stderr)
        return 2

    ok, lines = preflight.run(cfg, configcmd.section_errors(cfg))
    print("==> Preflight")
    print("\n".join(lines) if lines else "  (no checks configured)")
    if not ok:
        print("PREFLIGHT FAILED: fix the items above; nothing was started", file=sys.stderr)
        return 1
    print("PREFLIGHT OK")
    if args.preflight_only:
        return 0

    agent = sessions.agent()
    prompt = f"/ticket-run {args.ticket}"
    opts = {"permission_mode": args.permission_mode, "max_turns": args.max_turns,
            "settings_path": str(cfg.root / ".claude" / "settings.json")}
    if args.dry_run:
        print(shlex.join(agent.headless(prompt, **opts)))
        return 0

    print(f"==> Running {args.ticket} (timeout {args.timeout}s, max {args.max_turns} turns, "
          f"mode {args.permission_mode})")
    res = agent.run_headless(prompt, cwd=cfg.root, timeout=args.timeout, **opts)
    if res.timed_out:
        try:
            status_mod.set_status(cfg, args.ticket, "aborted",
                                  reason=f"cycle: wall-clock timeout after {args.timeout}s")
        except (state_mod.StateError, ValueError, signals.SignalError):
            pass
        print(f"ABORTED: {args.ticket} hit the {args.timeout}s timeout. State recorded; nothing merged.",
              file=sys.stderr)
        return 124
    if res.missing:
        print(f"h cycle: {agent.executable!r} is not installed", file=sys.stderr)
        return 2
    rc = res.rc
    if rc != 0:
        print(f"ABORTED: {args.ticket} exited {rc}. The reason:", file=sys.stderr)
        _show(cfg, args.ticket)
        return rc
    if not state_mod.expect(cfg, args.ticket, "in_review"):
        print(f"ABORTED: {args.ticket} exited 0 but did not reach in_review. The reason:", file=sys.stderr)
        _show(cfg, args.ticket)
        return 3
    print(f"==> {args.ticket} finished. Review the PR: this cycle never merges.")
    print(f"    Next: /ticket-pr-review {args.ticket} (cross-family review, then your merge).")
    for record in signals.load(cfg)[-20:]:
        print(f"    {record['at']} {record['type']} {record['ticket']}")
    return 0
