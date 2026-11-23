"""Append-only store for harness signals: the loop's record of where the harness was weak.

The emitters are mechanical (hooks and scripts), on events the model does not author and,
once written, cannot revise: the store sits under Tier B, so no write tool can reach it. The
only way in is this module, and it only appends.

* **Closed vocabulary.** An unknown ``type`` is rejected at the door, so a year of runs
  does not yield five incompatible record layouts.
* **Resolutions are records, not edits.** A ``scope_block`` later satisfied by an amendment
  is not rewritten; a ``resolution`` record referencing it is appended and :func:`load`
  folds the pair. A block that was amended means the scope was too narrow; a block that was
  never amended means the agent drifted. Same event, opposite lessons.
* **Never raises into a CLI caller.** :func:`main` turns every failure into exit 2.
* **The retro counts in code.** ``summary`` folds resolutions, selects a window (the last N
  tickets, a start date or a ticket list) and returns the counts and pairings
  harness-analyst reads, each with the record ids behind it, so a count in a retro note is never
  a model's estimate. ``--store`` reads other stores too (a main checkout's in-flight ticket, a
  ``git show`` of the default branch); records are deduplicated by id.

(The file is ``signals.py``, not ``signal.py``, so it never shadows the stdlib module.)
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
import uuid
from pathlib import Path

VALID_TYPES = frozenset(
    {
        "scope_block",         # a write was refused as out of scope
        "scope_amendment",     # scope was widened, with a justification
        "scope_escape",        # G0-scope found a changed file outside scope (a Bash write)
        "ac_iteration",        # an AC needed another GREEN attempt
        "test_escape",         # tests green, running app wrong: the sharpest signal there is
        "gate_failure",        # a gate went red after the agent believed it was done
        "evaluator_verdict",   # the runtime evaluator's full JSON
        "abort",               # the run stopped early, and why
        "review_verdict",      # the cross-family PR review: published or blocked, finding counts
        "review_disposition",  # the per-finding judgement of that review
        "hook_noop",           # a hook fired but filed nothing (the hook's health signal)
        "resolution",          # links a later outcome back to an earlier record
    }
)

#: Types with one mechanical emitter. The CLI refuses them, so a hand emit cannot
#: double-count what the owning script already recorded.
OWNED_TYPES = {
    "scope_amendment": "h state amend",
    "scope_block": "the PreToolUse guard",
    "scope_escape": "h scopecheck",
}


class SignalError(ValueError):
    """A record would violate the store's schema."""


def _now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def emit(cfg, event_type: str, ticket: str, phase: str | None = None, detail: dict | None = None) -> dict:
    """Validate and append one record. Returns the record as written."""
    if event_type not in VALID_TYPES:
        raise SignalError(f"unknown signal type {event_type!r}; expected one of {sorted(VALID_TYPES)}")
    if ticket != "-" and not cfg.is_ticket(ticket):
        raise SignalError(f"ticket {ticket!r} must match project.ticket_pattern or be '-'")
    if detail is not None and not isinstance(detail, dict):
        raise SignalError(f"detail must be a dict, got {type(detail).__name__}")

    record = {
        "id": uuid.uuid4().hex[:12],
        "at": _now(),
        "type": event_type,
        "ticket": ticket,
        "phase": phase,
        "detail": detail or {},
    }
    try:
        line = json.dumps(record, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise SignalError(f"detail is not JSON-serialisable: {exc}") from exc

    store = cfg.signals_store
    store.parent.mkdir(parents=True, exist_ok=True)
    # json.dumps escapes embedded newlines, so one record is always one physical line.
    with store.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    return record


def resolve(cfg, ref: str, resolution: str) -> dict:
    """Append a record stating how an earlier signal turned out. The referent is never touched."""
    if ref not in {rec["id"] for rec in _raw(cfg)}:
        raise SignalError(f"unknown signal id {ref!r}: nothing to resolve")
    return emit(cfg, "resolution", "-", detail={"ref": ref, "resolution": resolution})


def _raw(cfg, stores=None) -> list[dict]:
    """Every parseable record, in write order. Corrupt lines are skipped, not fatal."""
    records, seen = [], set()
    for store in stores or [cfg.signals_store]:
        for rec in _read(Path(store)):
            if rec["id"] not in seen:
                seen.add(rec["id"])
                records.append(rec)
    if stores:
        records.sort(key=lambda r: r.get("at", ""))
    return records


def _read(store: Path) -> list[dict]:
    if not store.is_file():
        return []
    records = []
    for line in store.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue  # a half-written line must not blind the analyst to the rest
        if isinstance(obj, dict) and "id" in obj and "type" in obj:
            records.append(obj)
    return records


def load(cfg, stores=None) -> list[dict]:
    """Records with resolutions folded in: each carries ``resolved`` (a string or ``None``)."""
    records = _raw(cfg, stores)
    by_id = {rec["id"]: rec for rec in records}
    folded = []
    for rec in records:
        if rec["type"] == "resolution":
            target = by_id.get(rec.get("detail", {}).get("ref"))
            if target is not None:
                target["resolved"] = rec.get("detail", {}).get("resolution")
            continue
        rec.setdefault("resolved", None)
        folded.append(rec)
    return folded


THIN_RECORDS, THIN_TICKETS = 30, 3


def _group(rows: dict, key: str, rec: dict) -> None:
    entry = rows.setdefault(key, {"count": 0, "tickets": [], "ids": []})
    entry["count"] += 1
    entry["ids"].append(rec["id"])
    if rec["ticket"] not in entry["tickets"]:
        entry["tickets"].append(rec["ticket"])


def window(records: list[dict], *, last: int | None = None, since: str | None = None,
           tickets: list[str] | None = None) -> tuple[list[str], list[dict]]:
    """``(tickets, records)`` in the window. Harness-level records (ticket ``-``) count when they were
    written between the window's first and last record (store order: timestamps are per second)."""
    order = []
    for rec in records:
        if rec["ticket"] != "-" and rec["ticket"] not in order and (not since or rec.get("at", "") >= since):
            order.append(rec["ticket"])
    if tickets:
        chosen = [t for t in order if t in tickets]
    elif last:
        chosen = order[-last:]
    else:
        chosen = order
    keep = [i for i, r in enumerate(records)
            if r["ticket"] in chosen and (not since or r.get("at", "") >= since)]
    if not keep:
        return chosen, []
    first, last_i = keep[0], keep[-1]
    keep_set = set(keep)
    return chosen, [r for i, r in enumerate(records)
                    if i in keep_set or (r["ticket"] == "-" and first <= i <= last_i)]


def summarize(records: list[dict], **selector) -> dict:
    """The counts and pairings a retro reads first; every group carries its record ids."""
    tickets, picked = window(records, **selector)
    by_type: dict[str, int] = {}
    by_ticket: dict[str, dict[str, int]] = {}
    blocks = {"amended": {}, "unresolved": {}, "other": {}}
    amendments, gates, aborts, noops, escapes, iterations = {}, {}, {}, {}, [], {}
    verdicts: dict[str, int] = {}
    dispositions: dict[str, dict[str, int]] = {}
    for rec in picked:
        kind, detail = rec["type"], rec.get("detail") or {}
        by_type[kind] = by_type.get(kind, 0) + 1
        per = by_ticket.setdefault(rec["ticket"], {})
        per[kind] = per.get(kind, 0) + 1
        if kind == "scope_block":
            bucket = {"amended": "amended", None: "unresolved"}.get(rec.get("resolved"), "other")
            _group(blocks[bucket], detail.get("path", "?"), rec)
        elif kind == "scope_amendment":
            _group(amendments, detail.get("glob", "?"), rec)
        elif kind == "gate_failure":
            _group(gates, detail.get("check", "?"), rec)
        elif kind == "abort":
            _group(aborts, detail.get("reason", "") or "?", rec)
        elif kind == "hook_noop":
            _group(noops, detail.get("reason", "") or "?", rec)
        elif kind == "ac_iteration":
            _group(iterations, f"{rec['ticket']} {detail.get('ac', '?')}", rec)
        elif kind == "test_escape":
            escapes.append({"id": rec["id"], "ticket": rec["ticket"], "ac": detail.get("ac"),
                            "finding": detail.get("finding")})
        elif kind == "review_verdict":
            outcome = detail.get("outcome", "?")
            verdicts[outcome] = verdicts.get(outcome, 0) + 1
        elif kind == "review_disposition":
            for row in detail.get("findings", []):
                source = row.get("source", "primary")
                cell = dispositions.setdefault(source, {})
                cell[row.get("disposition", "?")] = cell.get(row.get("disposition", "?"), 0) + 1
    return {
        "window": {"tickets": tickets, "records": len(picked),
                   "from": picked[0]["at"] if picked else None, "to": picked[-1]["at"] if picked else None,
                   "thin": len(picked) < THIN_RECORDS or len(tickets) < THIN_TICKETS},
        "by_type": dict(sorted(by_type.items())),
        "by_ticket": by_ticket,
        "scope_blocks": blocks,
        "amendment_globs": amendments,
        "gate_failures": gates,
        "ac_iterations": {k: v for k, v in sorted(iterations.items(), key=lambda kv: -kv[1]["count"])},
        "test_escapes": escapes,
        "aborts": aborts,
        "hook_noops": noops,
        "reviews": {"verdicts": verdicts, "dispositions": dispositions},
    }


def _parse_kv(pairs: list[str]) -> dict:
    detail = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise SignalError(f"--kv expects key=value, got {pair!r}")
        detail[key] = value
    return detail


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="h signal", description="append-only harness signal store")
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
    sum_p = sub.add_parser("summary", help="counts and pairings for /harness-retro, as JSON")
    pick = sum_p.add_mutually_exclusive_group()
    pick.add_argument("--last", type=int, default=None, metavar="N", help="the last N tickets in the store")
    pick.add_argument("--tickets", default=None, help="comma-separated ticket ids")
    sum_p.add_argument("--since", default=None, metavar="YYYY-MM-DD")
    sum_p.add_argument("--store", action="append", default=[], metavar="PATH",
                       help="read these stores instead of the configured one (repeatable)")
    return parser


def main(cfg, argv: list[str]) -> int:
    """CLI entry point. Never raises: hooks and wrappers depend on that."""
    try:
        args = _parser().parse_args(argv)
    except SystemExit:
        return 2
    try:
        if args.cmd == "emit":
            if args.event_type in OWNED_TYPES:
                raise SignalError(
                    f"{args.event_type} is emitted only by {OWNED_TYPES[args.event_type]}; "
                    "a hand emit would double-count it"
                )
            detail = _parse_kv(args.kv)
            if args.detail_json:
                extra = json.loads(args.detail_json)
                if not isinstance(extra, dict):
                    raise SignalError("--detail-json must be a JSON object")
                detail.update(extra)
            print(emit(cfg, args.event_type, args.ticket, phase=args.phase, detail=detail)["id"])
        elif args.cmd == "resolve":
            print(resolve(cfg, args.ref, args.resolution)["id"])
        elif args.cmd == "summary":
            stores = [Path(p) for p in args.store] or None
            for store in stores or []:
                if not store.is_file():
                    raise SignalError(f"--store {store}: no such file")
            selector = {"last": args.last, "since": args.since,
                        "tickets": args.tickets.split(",") if args.tickets else None}
            print(json.dumps(summarize(load(cfg, stores), **selector), indent=2, ensure_ascii=False))
        else:
            for rec in load(cfg)[-args.n :]:
                print(json.dumps(rec, ensure_ascii=False, sort_keys=True))
    except SignalError as exc:
        print(f"h signal: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # a broken store must not take down the caller
        print(f"h signal: could not write signal ({exc})", file=sys.stderr)
        return 2
    return 0
