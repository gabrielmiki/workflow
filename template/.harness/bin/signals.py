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


THIN_RECORDS, THIN_TICKETS = 30, 3


def _ts(value: str | None) -> datetime.datetime | None:
    try:
        return clock.parse(value) if value else None
    except ValueError:
        return None


def _minutes(start: str | None, end: str | None) -> float | None:
    a, b = _ts(start), _ts(end)
    return round((b - a).total_seconds() / 60, 1) if a and b else None


def phase_minutes(records: list[dict]) -> dict:
    """Minutes per phase, from consecutive ``phase`` records of one ticket. The phase still
    running at the last record has no end, so it is not counted."""
    last: dict[str, tuple[str, str]] = {}
    out: dict[str, dict] = {}
    for rec in records:
        if rec["type"] != "phase":
            continue
        ticket = rec["ticket"]
        if ticket in last:
            phase, start = last[ticket]
            spent = _minutes(start, rec.get("at"))
            if spent is not None:
                cell = out.setdefault(phase, {"minutes": 0.0, "tickets": []})
                cell["minutes"] = round(cell["minutes"] + spent, 1)
                if ticket not in cell["tickets"]:
                    cell["tickets"].append(ticket)
        last[ticket] = ((rec.get("detail") or {}).get("to") or rec.get("phase") or "?", rec.get("at"))
    return out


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
    import pause  # it records through this module

    tickets, picked = window(records, **selector)
    by_type: dict[str, int] = {}
    by_ticket: dict[str, dict[str, int]] = {}
    blocks = {"amended": {}, "unresolved": {}, "other": {}}
    amendments, gates, aborts, noops, escapes, iterations = {}, {}, {}, {}, [], {}
    verdicts: dict[str, int] = {}
    dispositions: dict[str, dict[str, int]] = {}
    causes: dict[str, dict] = {}
    pauses: dict[str, dict] = {}
    follow_ups: dict[str, dict] = {}
    compactions = {"count": 0, "unsafe": 0, "by_phase": {}, "ids": []}
    context_max: dict[str, int] = {}
    agents: dict[str, dict[str, int]] = {}
    audits = {"count": 0, "blocking_red": 0, "findings": {}, "exceptions": {}, "errors": []}
    dropped, proofs, finals = 0, {}, {"count": 0, "moved_after_dispose": 0}
    arbiter = {"answered": 0, "by_status": {}, "by_decision": {}, "agreed": 0, "disagreed": 0}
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
            _group(causes, detail.get("cause") or "?", rec)
        elif kind == pause.TYPE:
            _arbiter_tally(arbiter, detail, rec)
            _group(pauses, detail.get("class", "?"), rec)
            cell = pauses[detail.get("class", "?")]
            cell.setdefault("open", [])
            cell.setdefault("wait_minutes", [])
            if not pause.is_answer(rec.get("resolved")):
                cell["open"].append(rec["id"])
            else:
                waited = _minutes(rec.get("at"), rec.get("resolved_at"))
                if waited is not None:
                    cell["wait_minutes"].append(waited)
        elif kind == "follow_up":
            _group(follow_ups, detail.get("decision", "?"), rec)
        elif kind == "compaction":
            compactions["count"] += 1
            compactions["unsafe"] += 1 if detail.get("unsafe") else 0
            ph = detail.get("phase") or "?"
            compactions["by_phase"][ph] = compactions["by_phase"].get(ph, 0) + 1
            compactions["ids"].append(rec["id"])
        elif kind == "context_size":
            tokens = detail.get("tokens")
            if isinstance(tokens, int):
                ph = detail.get("phase") or "?"
                context_max[ph] = max(context_max.get(ph, 0), tokens)
        elif kind == "run_audit":
            audits["count"] += 1
            if not detail.get("ok") and not detail.get("report_only"):
                audits["blocking_red"] += 1
            for name in detail.get("findings", []):
                _group(audits["findings"], name.split(":")[0], rec)
            for name in detail.get("exceptions", []):
                _group(audits["exceptions"], name.split(":")[0], rec)
            if detail.get("error"):
                audits["errors"].append(rec["id"])
        elif kind == "agent_verdict":
            cell = agents.setdefault(detail.get("agent_type", "?"), {})
            cell[str(detail.get("verdict", "?"))] = cell.get(str(detail.get("verdict", "?")), 0) + 1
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
            dropped += detail.get("dropped_low_confidence", 0) or 0
        elif kind == "review_disposition":
            for row in detail.get("findings", []):
                source = row.get("source", "primary")
                cell = dispositions.setdefault(source, {})
                cell[row.get("disposition", "?")] = cell.get(row.get("disposition", "?"), 0) + 1
                proof = row.get("proof", "none")
                proofs[proof] = proofs.get(proof, 0) + 1
        elif kind == "review_final":
            finals["count"] += 1
            finals["moved_after_dispose"] += 1 if detail.get("moved_after_dispose") else 0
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
        "reviews": {"verdicts": verdicts, "dispositions": dispositions, "dropped_low_confidence": dropped,
                    "proof": proofs, "final": finals},
        "arbiter": arbiter,
        "gate_failure_causes": causes,
        "phase_minutes": phase_minutes(picked),
        "human_pauses": pauses,
        "follow_ups": follow_ups,
        "compactions": compactions,
        "context_max_tokens": context_max,
        "agent_verdicts": agents,
        "run_audits": audits,
    }


def _arbiter_tally(arbiter: dict, detail: dict, rec: dict) -> None:
    """Whether the human, once they answered, picked the option the arbiter suggested.

    Agreement is read from the answer text: it counts when the resolution starts with the
    arbiter's option label (``A``, ``A: ...``, ``1 - ...``). An answer in prose is neither.
    """
    import pause

    status = pause.arbiter_view(detail)["status"]
    if status == "not_recorded":
        return
    arbiter["by_status"][status] = arbiter["by_status"].get(status, 0) + 1
    answer = detail.get("arbiter")
    if not answer:
        return
    arbiter["answered"] += 1
    decision = answer.get("decision", "?")
    arbiter["by_decision"][decision] = arbiter["by_decision"].get(decision, 0) + 1
    option, resolved = str(answer.get("option") or "").strip(), rec.get("resolved")
    if not option or option.lower() == "none" or not isinstance(resolved, str):
        return
    head = resolved.strip().split()[0].rstrip(":.)-,") if resolved.strip() else ""
    if head.lower() == option.lower():
        arbiter["agreed"] += 1
    else:
        arbiter["disagreed"] += 1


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
