"""``h signal summary``: the counts and pairings ``/harness-retro`` reads first, as JSON.

    h signal summary [--last N | --tickets T-1,T-2] [--since YYYY-MM-DD] [--store PATH …]

It folds resolutions, selects a window (the last N tickets, a start date or a ticket list) and
returns the counts and pairings harness-analyst reads, each with the record ids behind it, so a
count in a retro note is never a model's estimate. ``--store`` reads other stores too (a main
checkout's in-flight ticket, a ``git show`` of the default branch); records are deduplicated by id.

The store itself is ``signals``: this only reads it.
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

from core.tools import clock
from core.rules import pause
from core.records import signals

THIN_RECORDS, THIN_TICKETS = 30, 3


class RetroError(Exception):
    """The summary refused its own arguments: a ``--store`` that is not a file."""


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
    tickets, picked = window(records, **selector)
    pause_waits = pause.waits(picked)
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
            elif rec["id"] in pause_waits:
                cell["wait_minutes"].append(round(pause_waits[rec["id"]] / 60, 1))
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


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="h signal summary", description="counts and pairings for /harness-retro, as JSON")
    pick = parser.add_mutually_exclusive_group()
    pick.add_argument("--last", type=int, default=None, metavar="N", help="the last N tickets in the store")
    pick.add_argument("--tickets", default=None, help="comma-separated ticket ids")
    parser.add_argument("--since", default=None, metavar="YYYY-MM-DD")
    parser.add_argument("--store", action="append", default=[], metavar="PATH",
                        help="read these stores instead of the configured one (repeatable)")
    return parser


def main(cfg, argv: list[str]) -> int:
    """CLI entry point. Never raises: exit 2 on a bad flag, a missing store or a broken one."""
    try:
        args = _parser().parse_args(argv)
    except SystemExit:
        return 2
    try:
        stores = [Path(p) for p in args.store] or None
        for store in stores or []:
            if not store.is_file():
                raise RetroError(f"--store {store}: no such file")
        selector = {"last": args.last, "since": args.since,
                    "tickets": args.tickets.split(",") if args.tickets else None}
        print(json.dumps(summarize(signals.load(cfg, stores), **selector), indent=2, ensure_ascii=False))
    except (RetroError, signals.SignalError) as exc:
        print(f"h signal: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # a broken store must not take down the caller
        print(f"h signal: could not write signal ({exc})", file=sys.stderr)
        return 2
    return 0
