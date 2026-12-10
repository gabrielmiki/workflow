"""``h signal emit|resolve|tail``: the command line of the signal store (ADR-0005, move 3).

``signals.py`` stores and reads the records; this module parses the arguments, calls it and
prints the result. It never raises: :func:`main` turns every failure into exit 2, because hooks
and wrappers depend on that. ``h signal summary`` is not here: ``verbs`` routes it to ``retro.py``.
"""

from __future__ import annotations

import argparse
import json
import sys

from core.records import signals


def _parse_kv(pairs: list[str]) -> dict:
    detail = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise signals.SignalError(f"--kv expects key=value, got {pair!r}")
        detail[key] = value
    return detail


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="h signal", description="append-only harness signal store",
                                     epilog="h signal summary: the retro counts, from retro.py")
    sub = parser.add_subparsers(dest="cmd", required=True)
    emit_p = sub.add_parser("emit", help="append one signal record")
    emit_p.add_argument("--type", dest="event_type", required=True)
    emit_p.add_argument("--ticket", required=True)
    emit_p.add_argument("--phase", default=None)
    emit_p.add_argument("--detail-json", default=None)
    emit_p.add_argument("--kv", action="append", default=[], metavar="KEY=VALUE")
    res_p = sub.add_parser("resolve", help="record how an earlier signal turned out")
    res_p.add_argument("--ref", required=True)
    res_p.add_argument("--as", dest="resolution", required=True)
    tail_p = sub.add_parser("tail", help="print the most recent records")
    tail_p.add_argument("-n", type=int, default=20)
    return parser


def main(cfg, argv: list[str]) -> int:
    """CLI entry point. Never raises: hooks and wrappers depend on that."""
    try:
        args = _parser().parse_args(argv)
    except SystemExit:
        return 2
    try:
        if args.cmd == "emit":
            if args.event_type in signals.OWNED_TYPES:
                raise signals.SignalError(
                    f"{args.event_type} is emitted only by {signals.OWNED_TYPES[args.event_type]}; "
                    "a hand emit would double-count it"
                )
            detail = _parse_kv(args.kv)
            if args.detail_json:
                extra = json.loads(args.detail_json)
                if not isinstance(extra, dict):
                    raise signals.SignalError("--detail-json must be a JSON object")
                detail.update(extra)
            print(signals.emit(cfg, args.event_type, args.ticket, phase=args.phase, detail=detail)["id"])
        elif args.cmd == "resolve":
            print(signals.resolve(cfg, args.ref, args.resolution)["id"])
        else:
            for rec in signals.load(cfg)[-args.n :]:
                print(json.dumps(rec, ensure_ascii=False, sort_keys=True))
    except signals.SignalError as exc:
        print(f"h signal: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # a broken store must not take down the caller
        print(f"h signal: could not write signal ({exc})", file=sys.stderr)
        return 2
    return 0
