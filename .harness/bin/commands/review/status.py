"""``h state set-status``: move a ticket's status once the target's preconditions hold (ADR-0003).

    h state set-status <ID> --status <in_progress|paused|aborted|in_review|done> [--reason …]
                       [--human-override WHY]

* ``in_progress -> in_review``: a passing ``h audit`` at the checked-out commit;
* ``-> done``: a merged review receipt (``h review finalize``), or ``--human-override``, the
  human's reason for recording a merge without one, which is kept and signalled. With a merged
  receipt the override is refused: it would record a bypass that did not happen.

``state.py`` owns the transition graph and the write; this module owns the preconditions, which
read the run audit and the review receipt. ``verbs`` routes ``state set-status`` here.
"""

from __future__ import annotations

import argparse
import json
import sys

from commands.review import audit
from core.rules import receipt as receipt_mod
from core.records import signals
from core.records import state as state_mod


def set_status(cfg, ticket: str, status: str, reason: str | None = None,
               human_override: str | None = None) -> dict:
    """Move the ticket along ``state.TRANSITIONS`` once the target status's preconditions hold;
    see the module docstring. Raises ``state.StateError`` with the reason it may not."""
    st = state_mod.read(cfg, ticket)
    if st is None:
        raise state_mod.StateError(f"no state for {ticket}: run `h state init` first")
    if not state_mod.check_transition(st, ticket, status):
        return st
    if st.get("status", "in_progress") == "in_progress" and status == "in_review":
        problem = audit.not_passing(cfg, ticket)
        if problem:
            raise state_mod.StateError(f"{ticket}: in_review needs a passing h audit at HEAD, and {problem}. "
                                       f"Run h audit {ticket} --pr-body <file> (/ticket-close)")
    override = (human_override or "").strip()
    if human_override is not None and (status != "done" or not override):
        raise state_mod.StateError("--human-override is for done only, with the human's reason")
    merged = receipt_mod.reached(receipt_mod.of(st), receipt_mod.MERGED)
    if status == "done" and merged and override:
        raise state_mod.StateError(f"{ticket}: the review is merged, so done needs no --human-override; drop it")
    if status == "done" and not merged and not override:
        raise state_mod.StateError(f"{ticket}: done needs a merged review: h review finalize {ticket}. Only the "
                                   "human records a merge without one")
    return state_mod.write_status(cfg, ticket, status, reason=reason, override=override or None)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="h state set-status",
                                     description="move a ticket's status, once its preconditions hold")
    parser.add_argument("ticket")
    parser.add_argument("--status", required=True, help="in_progress | paused | aborted | in_review | done")
    parser.add_argument("--reason", default=None)
    parser.add_argument("--human-override", dest="human_override", default=None, metavar="WHY",
                        help="done without a merged review: the human's own record of a merge, with why")
    return parser


def main(cfg, argv: list[str]) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit:
        return 2
    try:
        set_status(cfg, args.ticket, args.status, reason=args.reason, human_override=args.human_override)
    except (state_mod.StateError, signals.SignalError, OSError, json.JSONDecodeError) as exc:
        print(f"h state: {exc}", file=sys.stderr)
        return 2
    print(f"{args.ticket} -> {args.status}")
    return 0
