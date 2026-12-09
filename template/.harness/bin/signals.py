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
* **The retro counts elsewhere.** ``h signal summary`` is ``retro.py``: it reads this store.

(The file is ``signals.py``, not ``signal.py``, so it never shadows the stdlib module.)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

import clock

VALID_TYPES = frozenset(
    {
        "scope_block",         # a write was refused as out of scope
        "scope_amendment",     # scope was widened, with a justification
        "scope_escape",        # G0-scope found a changed file outside scope (a Bash write) or an evidence file
        "ac_iteration",        # an AC needed another GREEN attempt
        "test_escape",         # tests green, running app wrong: the sharpest signal there is
        "gate_failure",        # a gate went red after the agent believed it was done
        "evaluator_verdict",   # the runtime evaluator's full JSON
        "abort",               # the run stopped early, and why
        "review_verdict",      # the cross-family PR review: published or blocked, finding counts
        "review_disposition",  # the per-finding judgement of that review, with its proof kind
        "review_final",        # h review final: the head the human merges, after the corrections
        "hook_noop",           # a hook fired but filed nothing (the hook's health signal)
        "resolution",          # links a later outcome back to an earlier record
        # What the harness could not measure before (minutes per phase, waits on the human,
        # follow-ups left unfiled, context pressure, reviewer verdicts by mode):
        "phase",               # h state init / set-phase: {from, to}
        "human_pause",         # a question to the human: {class, question}; resolved with the answer
        "follow_up",           # one row of /ticket-close's Follow-ups table and where it went
        "compaction",          # the context hook, before a compaction: {trigger, phase, tokens, unsafe?}
        "compaction_resumed",  # the context hook, after a compaction: {phase}
        "context_size",        # the context hook, at each phase change: {phase, tokens}
        "agent_verdict",       # the SubagentStop hook: every reviewer verdict, BLOCKED included
        "run_audit",           # h audit: {ok, report_only, forced, head, findings: ["<check>:<gate>"], exceptions}
        "status_override",     # h state set-status --human-override: done without a merged review: {status, reason}
        "checkpoint",          # a fleet worker waits at C1 or C3 for the lead to compact it: {name}
        "gate_run",            # h quiet / h gate: a run of 10 minutes or more: {name, rc, minutes, started}
    }
)

#: ``human_pause`` classes. The human decides every one. ``h review arbitrate`` records them, and
#: attaches a second opinion (the arbiter, when enabled) to all but merge, foundation,
#: compliance and adr.
PAUSE_CLASSES = frozenset(
    {"merge", "foundation", "compliance", "adr", "ac_approval", "technical", "routing", "mechanical"}
)

#: ``checkpoint`` names: where a fleet worker stops for the lead to compact it.
CHECKPOINTS = frozenset({"C1", "C3"})

#: ``follow_up`` decisions: where a leftover item went.
FOLLOW_UP_DECISIONS = frozenset({"new_ticket", "comment_on", "bundle_into", "drop"})

#: Types with one mechanical emitter. The CLI refuses them, so a hand emit cannot
#: double-count what the owning script already recorded.
OWNED_TYPES = {
    "scope_amendment": "h state amend",
    "scope_block": "the PreToolUse guard",
    "scope_escape": "h scopecheck",
    "phase": "h state set-phase",
    "compaction": "the context hook",
    "compaction_resumed": "the context hook",
    "context_size": "the context hook",
    "agent_verdict": "the SubagentStop hook",
    "run_audit": "h audit",
    "review_final": "h review final",
    "gate_run": "h quiet and h gate",
}


class SignalError(ValueError):
    """A record would violate the store's schema."""


def _check_detail(event_type: str, detail: dict) -> None:
    """Required fields for the types whose analysis depends on them."""
    if event_type == "human_pause":
        if detail.get("class") not in PAUSE_CLASSES:
            raise SignalError(f"human_pause class {detail.get('class')!r} not in {sorted(PAUSE_CLASSES)}")
        if not str(detail.get("question") or "").strip():
            raise SignalError("human_pause needs the question that was asked (--kv question=…)")
    if event_type == "checkpoint" and detail.get("name") not in CHECKPOINTS:
        raise SignalError(f"checkpoint name {detail.get('name')!r} not in {sorted(CHECKPOINTS)} (--kv name=C1)")
    if event_type == "follow_up" and detail.get("decision") not in FOLLOW_UP_DECISIONS:
        raise SignalError(
            f"follow_up decision {detail.get('decision')!r} not in {sorted(FOLLOW_UP_DECISIONS)}"
        )


def emit(cfg, event_type: str, ticket: str, phase: str | None = None, detail: dict | None = None, *,
         session_id: str | None = None, at: str | None = None, store: Path | None = None) -> dict:
    """Validate and append one record. Returns the record as written.

    Every record carries ``checkout`` (the folder that wrote it, which tells parallel checkouts
    apart) and ``session_id``: hooks pass the one in their payload, everything else runs in the
    session's own shell and falls back to ``CLAUDE_CODE_SESSION_ID``. ``store`` overrides the
    configured store (the context hook's log for records that belong to no ticket).
    """
    if event_type not in VALID_TYPES:
        raise SignalError(f"unknown signal type {event_type!r}; expected one of {sorted(VALID_TYPES)}")
    if ticket != "-" and not cfg.is_ticket(ticket):
        raise SignalError(f"ticket {ticket!r} must match project.ticket_pattern or be '-'")
    if detail is not None and not isinstance(detail, dict):
        raise SignalError(f"detail must be a dict, got {type(detail).__name__}")
    _check_detail(event_type, detail or {})

    record = {
        "id": uuid.uuid4().hex[:12],
        "at": at or clock.stamp(),
        "type": event_type,
        "ticket": ticket,
        "phase": phase,
        "checkout": cfg.root.name,
        "session_id": session_id or os.environ.get("CLAUDE_CODE_SESSION_ID", ""),
        "detail": detail or {},
    }
    try:
        line = json.dumps(record, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise SignalError(f"detail is not JSON-serialisable: {exc}") from exc

    store = Path(store) if store is not None else cfg.signals_store
    store.parent.mkdir(parents=True, exist_ok=True)
    # json.dumps escapes embedded newlines, so one record is always one physical line.
    with store.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    return record


def emit_or_warn(cfg, who: str, event_type: str, ticket: str, phase: str | None = None,
                 detail: dict | None = None) -> dict | None:
    """``emit``, for a command whose own result matters more than its record: a failure is
    printed (``<who>: signal not recorded (...)``) and ``None`` returned, never raised."""
    try:
        return emit(cfg, event_type, ticket, phase=phase, detail=detail)
    except Exception as exc:  # telemetry never decides a commit, a gate or an audit
        print(f"{who}: signal not recorded ({exc})", file=sys.stderr)
        return None


def resolve(cfg, ref: str, resolution: str) -> dict:
    """Append a record stating how an earlier signal turned out. The referent is never touched.

    Resolving a ``human_pause`` is how the human's answer is recorded; ``answered_at`` makes
    the wait computable.
    """
    by_id = {rec["id"]: rec for rec in _raw(cfg)}
    if ref not in by_id:
        raise SignalError(f"unknown signal id {ref!r}: nothing to resolve")
    now = clock.stamp()
    detail = {"ref": ref, "resolution": resolution}
    if by_id[ref].get("type") == "human_pause":
        if not (resolution or "").strip():
            raise SignalError(f"{ref} is a question for the human: resolve it with the answer, not a blank")
        detail["answered_at"] = now
    return emit(cfg, "resolution", "-", detail=detail, at=now)


def _raw(cfg, stores=None) -> list[dict]:
    """Every parseable record, in write order. Corrupt lines are skipped, not fatal."""
    records, seen = [], set()
    for store in stores or [cfg.signals_store]:
        for rec in read(Path(store)):
            if rec["id"] not in seen:
                seen.add(rec["id"])
                records.append(rec)
    if stores:
        records.sort(key=lambda r: r.get("at", ""))
    return records


def read(store: Path) -> list[dict]:
    """One store's records in file order, resolutions included. The one parser of a store file.

    A missing store has none. A half-written or corrupt line is skipped and undecodable bytes are
    replaced: a store another checkout is still writing (a fleet slot's) must not blind the reader.
    """
    if not store.is_file():
        return []
    records = []
    for line in store.read_text(encoding="utf-8", errors="replace").splitlines():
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


def resolutions(records: list[dict]) -> dict[str, dict]:
    """The ``resolution`` record that settles each ref, by the ref it names. A later one wins."""
    return {(rec.get("detail") or {}).get("ref"): rec for rec in records if rec["type"] == "resolution"}


def load(cfg, stores=None) -> list[dict]:
    """Records with resolutions folded in: each carries ``resolved`` (a string or ``None``)."""
    records = _raw(cfg, stores)
    settled = resolutions(records)
    folded = []
    for rec in records:
        if rec["type"] == "resolution":
            continue
        answer = settled.get(rec["id"])
        rec["resolved"] = (answer.get("detail") or {}).get("resolution") if answer else rec.get("resolved")
        rec["resolved_at"] = answer.get("at") if answer else rec.get("resolved_at")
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
