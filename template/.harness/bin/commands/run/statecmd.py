"""``h state …``: the command line of the ticket state (ADR-0005, move 2).

    h state init|draft|show|amend|set-phase|bump|expect|release|active …

``state.py`` reads and writes the state; this module parses the arguments, calls it and prints
the result. ``h state set-status`` is not here: ``verbs`` routes it to ``status.py``, which checks
the target status's preconditions first.
"""

from __future__ import annotations

import argparse
import json
import sys

from core.records import signals
from core.records import state


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="h state", description="single writer of ticket state",
                                     epilog="h state set-status: the status change, from status.py")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", help="arm the guard for a ticket")
    p.add_argument("ticket")
    p.add_argument("--area", required=True)
    p.add_argument("--allowed-path", action="append", default=[], required=True)
    p.add_argument("--ac", action="append", default=[], required=True, metavar="AC-NN[=ROUTE]",
                   help="an AC and its proof route (probe | pin+mutant | none; see proofs.py)")
    p.add_argument("--route-reason", action="append", default=[], metavar="AC-NN=WHY",
                   help="required for an AC whose route is none")
    p.add_argument("--handoff", default=None)
    p = sub.add_parser("draft", help="register a ticket before approval (guard stays inert)")
    p.add_argument("ticket")
    p.add_argument("--area", required=True)
    p.add_argument("--handoff", required=True)
    p = sub.add_parser("show", help="print the state as JSON")
    p.add_argument("ticket", nargs="?")
    p = sub.add_parser("amend", help="widen scope, with justification")
    p.add_argument("ticket")
    p.add_argument("--glob", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--agent-id", dest="agent_id", default=None)
    p.add_argument("--break", dest="break_id", default=None,
                   help="group globs fixing one break: only the first uses budget")
    p = sub.add_parser("set-phase")
    p.add_argument("ticket")
    p.add_argument("--phase", required=True)
    p = sub.add_parser("bump", help="increment a run counter")
    p.add_argument("ticket")
    p.add_argument("--counter", required=True)
    p.add_argument("--key", default=None)
    p = sub.add_parser("expect", help="exit 0 only if the ticket is in --status")
    p.add_argument("ticket")
    p.add_argument("--status", required=True)
    p = sub.add_parser("release", help="clear the active pointer (after finalize)")
    p.add_argument("ticket")
    sub.add_parser("active", help="print the armed ticket id, if any")
    return parser


def main(cfg, argv: list[str]) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit:
        return 2
    try:
        if args.cmd == "init":
            acs, routes, reasons = state.parse_acs(cfg, args.ac, args.route_reason)
            st = state.init(cfg, args.ticket, args.area, args.allowed_path, acs, handoff=args.handoff,
                      proof_routes=routes, route_reasons=reasons)
            print(f"armed {st['ticket']} ({st['loop']}): {len(st['allowed_paths'])} allowed_paths, "
                  f"{len(st['acceptance_criteria'])} ACs")
            if routes:
                print("proof routes: " + ", ".join(f"{ac}={routes[ac]}" for ac in acs))
        elif args.cmd == "draft":
            state.draft(cfg, args.ticket, args.area, args.handoff)
            print(f"{args.ticket}: draft (not armed); reviewer verdicts are filed to {args.handoff}")
        elif args.cmd == "show":
            ticket = args.ticket or state.active_ticket(cfg)
            if not ticket:
                print("no active ticket", file=sys.stderr)
                return 1
            print(json.dumps(state.read(cfg, ticket), indent=2, sort_keys=True))
        elif args.cmd == "amend":
            res = state.amend(cfg, args.ticket, args.glob, args.reason, agent_id=args.agent_id, break_id=args.break_id)
            note = "already granted" if res["duplicate"] else "granted"
            mirror = "mirrored to handoff" if res["mirrored"] else "NOT mirrored (no handoff)"
            print(f"{note}: {res['amendment']['glob']} — {mirror}")
        elif args.cmd == "set-phase":
            state.set_phase(cfg, args.ticket, args.phase)
            print(f"{args.ticket} phase -> {args.phase}")
        elif args.cmd == "bump":
            print(json.dumps(state.bump(cfg, args.ticket, args.counter, key=args.key)["counters"], sort_keys=True))
        elif args.cmd == "expect":
            if not state.expect(cfg, args.ticket, args.status):
                st = state.read(cfg, args.ticket)
                print(f"{args.ticket}: expected {args.status}, found "
                      f"{st.get('status') if st else 'no state'}", file=sys.stderr)
                return 1
            print(f"{args.ticket} is {args.status}")
        elif args.cmd == "release":
            print(f"released {args.ticket}" if state.release(cfg, args.ticket) else f"{args.ticket} was not active")
        else:
            ticket = state.active_ticket(cfg)
            if not ticket:
                return 1
            print(ticket)
    except (state.StateError, signals.SignalError, OSError, json.JSONDecodeError) as exc:
        print(f"h state: {exc}", file=sys.stderr)
        return 2
    return 0
