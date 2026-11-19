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

(The file is ``signals.py``, not ``signal.py``, so it never shadows the stdlib module.)
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
import uuid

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


def _raw(cfg) -> list[dict]:
    """Every parseable record, in write order. Corrupt lines are skipped, not fatal."""
    store = cfg.signals_store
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


def load(cfg) -> list[dict]:
    """Records with resolutions folded in: each carries ``resolved`` (a string or ``None``)."""
    records = _raw(cfg)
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
