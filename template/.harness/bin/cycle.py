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

The project's ``.claude/settings.json`` is passed explicitly with ``--settings``. A headless
``claude -p`` ignores a project's ``permissions.allow`` until the workspace has been trusted in an
interactive session, and then every allowed command, ``h`` itself included, waits for an approval
nobody can give. The hooks run either way; only the allow rules depend on it.
"""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys

import acrun
import actrace
import fleet
import preflight
import review
import scan
import signals
import state as state_mod
import status as status_mod
import ticket as ticket_mod

AGENT = "claude"
REFUSED_MODES = frozenset({"bypassPermissions"})


def invocation(ticket: str, max_turns: int, mode: str, settings: str) -> list[str]:
    return [AGENT, "-p", f"/ticket-run {ticket}", "--permission-mode", mode, "--max-turns", str(max_turns),
            "--settings", settings]


def _show(cfg, ticket: str) -> None:
    st = state_mod.read(cfg, ticket)
    if st is None:
        print(f"  (no state for {ticket}: the run stopped before /ticket-normalize armed it)", file=sys.stderr)
        return
    print(f"  status={st.get('status')} phase={st.get('phase')} reason={st.get('reason', '')}", file=sys.stderr)


def section_errors(cfg) -> list[str]:
    """Errors from each section's own parser, so ``h config`` and preflight catch a bad ``[review]``,
    ``[review.arbiter]``, ``[fleet]``, scan pattern, ``[tracker]``, AC runner, ``ac.tag`` or ``[mutant]``
    before the step that reads it.

    The parsers stay with what they configure (``review``, ``fleet``, ``scan``, ``ticket``, ``acrun``,
    ``actrace``). ``load`` does not run them: the guard loads the config on every write and must stay light,
    and a mistake in one of these sections must not block every write.

    Collected here, in layer 4, because ``fleet.settings`` is one of them: ``config`` (layer 2) and
    ``preflight`` (layer 3) may not import the fleet, so ``h config``, ``h preflight`` and the cycle pass
    these errors in.
    """
    errors = []
    for parse in (review.settings, review.arbiter_settings, review.lens_settings, fleet.settings, scan.patterns,
                  ticket_mod.tracker, acrun.settings, actrace.check_tag):
        try:
            parse(cfg)
        except (fleet.FleetError, ValueError) as exc:  # ValueError: ConfigError and scan's
            errors.append(str(exc))
        except (OSError, KeyError) as exc:  # the review schema the categories come from
            errors.append(f"{parse.__module__}.{parse.__name__}: cannot read what it checks against: {exc}")
    return list(dict.fromkeys(errors))  # the arbiter's parser runs the review's first: one report each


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

    ok, lines = preflight.run(cfg, section_errors(cfg))
    print("==> Preflight")
    print("\n".join(lines) if lines else "  (no checks configured)")
    if not ok:
        print("PREFLIGHT FAILED: fix the items above; nothing was started", file=sys.stderr)
        return 1
    print("PREFLIGHT OK")
    if args.preflight_only:
        return 0

    command = invocation(args.ticket, args.max_turns, args.permission_mode,
                         str(cfg.root / ".claude" / "settings.json"))
    if args.dry_run:
        print(shlex.join(command))
        return 0

    print(f"==> Running {args.ticket} (timeout {args.timeout}s, max {args.max_turns} turns, "
          f"mode {args.permission_mode})")
    try:
        rc = subprocess.run(command, cwd=cfg.root, timeout=args.timeout, check=False,
                            stdin=subprocess.DEVNULL).returncode  # noqa: S603
    except subprocess.TimeoutExpired:
        try:
            status_mod.set_status(cfg, args.ticket, "aborted",
                                  reason=f"cycle: wall-clock timeout after {args.timeout}s")
        except (state_mod.StateError, ValueError, signals.SignalError):
            pass
        print(f"ABORTED: {args.ticket} hit the {args.timeout}s timeout. State recorded; nothing merged.",
              file=sys.stderr)
        return 124
    except FileNotFoundError:
        print(f"h cycle: {AGENT!r} is not installed", file=sys.stderr)
        return 2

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
