"""``h audit``: check a ticket run's claims against what the harness itself recorded.

    h audit <ID> --pr-body <file | -> [--base REF] [--report-only]

The gates check the code; this checks that the gates really ran. Every gate here is an ``h`` verb
that writes its own outcome and time into the ticket state, which no write tool can reach, and
G1's verdict is the SubagentStop hook's ``agent_verdict`` record, which ``h signal emit`` refuses.
So the audit reads the state, the signal store, git and the PR body draft. It needs no session
transcript, guesses no exit code, and works with any agent tool. Findings:

* ``gate_not_run``      a required gate has no record (G0, G0-scope, G0b, G1, G2; G0b is not
  required for a ``verify-only`` area, G1 only when ``[runtime]`` is configured);
* ``gate_red``          its last record is not green (G1: the verdict is not ``PASS``);
* ``gate_stale``        its last record is older than the last production commit;
* ``prepare_missing``   ``[runtime] up``/``prepare`` is configured and no green ``h gate prepare``
  came before the G1 verdict;
* ``g1_not_by_route``   a G1 ``PASS`` in which an AC is not proven by its declared proof route:
  ``probe`` without probe evidence, ``pin+mutant`` without mutant evidence or without a fresh
  ``killed`` record from ``h mutant``, ``none`` not reported ``accepted_gap``;
* ``g1_no_probe``       a ticket without routes, a G1 ``PASS`` with no probe evidence, and
  production code changed;
* ``evidence_missing``  the PR body has no AC↦test table (rows ``| AC-NN | `path/to/test` |``);
* ``evidence_mismatch`` the table differs from the tags the tests carry (the scan G0 uses).

Listed under ``exceptions``, never as findings: ``accepted_gap:<AC>`` (an AC routed ``none``, with
the human's reason) and ``g1_exception:<pause id>`` (a ``BLOCKED`` G1 the human let go on: an
answered ``human_pause`` with phase ``g1`` after the verdict). The PR reports such a G1 as
"BLOCKED: human exception", never as PASS.

A G1 verdict filed with ``h verdict file`` (the manual fallback) does not count: only the hook's.

**Warm-up.** For the first ``[audit] warmup`` audited tickets (default 3, counted from earlier
``run_audit`` records) it only reports; then a finding blocks. ``--report-only`` forces it.

Prints one JSON object and appends a ``run_audit`` signal. Exit ``0`` clean or report-only, ``1``
findings, ``2`` could not audit (report-only never turns 2 into 0).
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys

import actrace
import guard
import proc
import review
import scopecheck
import signals
import state as state_mod

EVALUATOR = "runtime-evaluator"
ROUTE_EVIDENCE = {"probe": {"probe"}, "pin+mutant": {"mutant"}}
DEFAULT_NON_PRODUCTION = ("**/*.md", "docs/**")
_ROW = re.compile(r"^\|\s*(AC-\d{2})\s*\|(.*)$")
_CODE = re.compile(r"`([^`\s]+)`")


class AuditError(RuntimeError):
    """The run cannot be audited at all. Never the same thing as a clean audit."""


EPOCH = datetime.datetime.min.replace(tzinfo=datetime.UTC)


def _when(stamp: str | None) -> datetime.datetime:
    """A record's time; a record with none counts as the oldest possible (so it is stale)."""
    if not stamp:
        return EPOCH
    parsed = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.UTC)


def settings(cfg) -> dict:
    raw = cfg.raw.get("audit") or {}
    return {"warmup": raw.get("warmup", 3),
            "non_production": list(raw.get("non_production", DEFAULT_NON_PRODUCTION))}


def is_production(cfg, path: str, non_production) -> bool:
    test_globs = (cfg.raw.get("paths") or {}).get("test_globs", [])
    # Harness and foundation paths never ship in a feature commit (G0-scope catches them); tests,
    # evidence and the configured non-production paths cannot change what a gate measured.
    return not (guard.matches_any(path, test_globs) or guard.matches_any(path, cfg.always_allow)
                or guard.matches_any(path, cfg.deny_all) or guard.matches_any(path, non_production))


def commits(cfg, base: str) -> list[tuple[datetime.datetime, list[str]]]:
    """``(author date, files)`` per commit on the branch. Author dates: a rebase rewrites the others."""
    rc, out = proc.git(cfg.root, "log", "--format=%x01%aI", "--name-only", f"{base}..HEAD")
    if rc != 0:
        raise AuditError(f"git log {base}..HEAD failed: {out.strip()[-200:]}")
    result = []
    for chunk in out.split("\x01")[1:]:
        lines = [line for line in chunk.splitlines() if line.strip()]
        if lines:
            result.append((_when(lines[0]), lines[1:]))
    return result


def required_gates(cfg, st: dict) -> list[str]:
    gates = ["G0", "G0-scope"]
    if st.get("loop") != "verify-only":
        gates.append("G0b")
    if "runtime" in cfg.raw:
        gates.append("G1")
    return gates + ["G2"]


def g1_verdicts(ticket: str, records: list[dict]) -> list[dict]:
    """The evaluator's verdicts as the SubagentStop hook recorded them, oldest first."""
    out = [r for r in records if r["type"] == "agent_verdict" and r["ticket"] == ticket
           and (r.get("detail") or {}).get("agent_type") == EVALUATOR]
    return sorted(out, key=lambda r: r["at"])


def g1_exception(ticket: str, records: list[dict], after: str) -> str | None:
    pauses = [r for r in records if r["type"] == "human_pause" and r["ticket"] == ticket
              and r.get("phase") == "g1" and r["at"] >= after and r.get("resolved") is not None]
    return pauses[-1]["id"] if pauses else None


def _unproven(ac: str, declared: str, status: str | None, reported: dict | None, st: dict,
              since: datetime.datetime | None) -> str | None:
    if declared == "none":
        return None if status == "accepted_gap" else f"{ac} is routed none and must be accepted_gap, found {status}"
    if reported is None:
        return f"{ac} is not reported under any route (declared {declared})"
    if reported.get("route") != declared:
        return f"{ac} was judged by {reported.get('route')}, declared {declared}"
    if status != "pass":
        return f"{ac} is {status}"
    missing = ROUTE_EVIDENCE.get(declared, set()) - set(reported.get("sources") or [])
    if missing:
        return f"{ac} ({declared}) has no {' or '.join(sorted(missing))} evidence"
    if declared == "pin+mutant":
        rec = (st.get("gates") or {}).get(f"mutant:{ac}") or {}
        if rec.get("result") != "killed":
            return f"{ac}: no killed result from h mutant in the state"
        if since is not None and _when(rec.get("at")) < since:
            return f"{ac}: the h mutant run is older than the last production commit"
    return None


def judge_g1(cfg, st: dict, records: list[dict], last_prod, has_prod: bool, findings, exceptions):
    ticket = st["ticket"]
    verdicts = g1_verdicts(ticket, records)
    if not verdicts:
        findings.append({"check": "gate_not_run", "gate": "G1",
                         "detail": "no runtime-evaluator verdict recorded by the SubagentStop hook "
                                   "(h verdict file does not count)"})
        return
    last = verdicts[-1]
    detail = last.get("detail") or {}
    verdict = str(detail.get("verdict"))
    at = _when(last["at"])
    runtime = cfg.raw.get("runtime") or {}
    if runtime.get("up") or runtime.get("prepare"):
        prep = (st.get("gates") or {}).get("G1-prepare") or {}
        if not prep.get("ok") or _when(prep.get("at")) > at:
            findings.append({"check": "prepare_missing", "gate": "G1",
                             "detail": "no green `h gate prepare` before the G1 verdict"})
    if last_prod is not None and at < last_prod:
        findings.append({"check": "gate_stale", "gate": "G1",
                         "detail": f"verdict {last['at']} is older than the last production commit"})
    if verdict != "PASS":
        pause = g1_exception(ticket, records, last["at"]) if verdict == "BLOCKED" else None
        if pause:
            exceptions.append({"check": "g1_exception", "gate": "G1", "pause": pause,
                               "detail": f"G1 is BLOCKED; a human let the run go on (pause {pause}). "
                                         "Report it as BLOCKED with that exception, never as PASS"})
        else:
            findings.append({"check": "gate_red", "gate": "G1", "detail": f"the last verdict is {verdict}"})
        return
    routes = st.get("proof_routes")
    if routes:
        reported, statuses = detail.get("ac_routes") or {}, detail.get("ac_status") or {}
        problems = [p for ac, route in sorted(routes.items())
                    if (p := _unproven(ac, route, statuses.get(ac), reported.get(ac), st, last_prod))]
        if problems:
            findings.append({"check": "g1_not_by_route", "gate": "G1", "detail": "; ".join(problems)})
            return
        reasons = st.get("route_reasons") or {}
        exceptions += [{"check": "accepted_gap", "gate": "G1", "ac": ac,
                        "detail": f"{ac} has no proof, accepted at the AC approval: {reasons.get(ac, '?')}"}
                       for ac, route in sorted(routes.items()) if route == "none"]
    elif has_prod and "probe" not in (detail.get("evidence_sources") or []):
        findings.append({"check": "g1_no_probe", "gate": "G1",
                         "detail": "PASS on test evidence only, although production code changed"})


def evidence(cfg, st: dict, pr_body: str) -> list[dict]:
    claimed = set()
    for line in pr_body.splitlines():
        row = _ROW.match(line.strip())
        if row:
            claimed |= {(row.group(1), path.split("::")[0]) for path in _CODE.findall(row.group(2))}
    if not claimed:
        return [{"check": "evidence_missing", "gate": "G0",
                 "detail": "the PR body has no AC↦test table (rows `| AC-NN | `path/to/test` |`)"}]
    scope = [*st.get("allowed_paths", []), *(a["glob"] for a in st.get("amendments", []))]
    found, _ = actrace.scan(cfg, st["ticket"], scope)
    real = {(ac, e["file"]) for ac, entries in found.items() for e in entries}
    if claimed == real:
        return []

    def show(rows):
        return ", ".join(f"{ac} {f}" for ac, f in sorted(rows)) or "none"

    return [{"check": "evidence_mismatch", "gate": "G0",
             "detail": f"in the PR body, not in the suite: {show(claimed - real)}; "
                       f"in the suite, not in the PR body: {show(real - claimed)}"}]


def audit(cfg, ticket: str, pr_body: str, base: str | None = None) -> dict:
    st = state_mod.read(cfg, ticket)
    if st is None or st.get("status") == "draft":
        raise AuditError(f"no armed state for {ticket}")
    conf = settings(cfg)
    branch = commits(cfg, base or scopecheck.default_base(cfg))
    prod = [at for at, files in branch if any(is_production(cfg, f, conf["non_production"]) for f in files)]
    last_prod = max(prod) if prod else None
    records = signals.load(cfg)
    findings: list[dict] = []
    exceptions: list[dict] = []
    gates = {}
    for gate in required_gates(cfg, st):
        if gate == "G1":
            judge_g1(cfg, st, records, last_prod, bool(prod), findings, exceptions)
            continue
        rec = (st.get("gates") or {}).get(gate)
        gates[gate] = rec
        if rec is None:
            findings.append({"check": "gate_not_run", "gate": gate, "detail": f"no {gate} record for {ticket}"})
            continue
        if not rec.get("ok"):
            findings.append({"check": "gate_red", "gate": gate, "detail": f"the last {gate} run was red"})
        if last_prod is not None and _when(rec.get("at")) < last_prod:
            findings.append({"check": "gate_stale", "gate": gate,
                             "detail": f"last run {rec.get('at')} is older than the last production commit "
                                       f"{last_prod.isoformat()}"})
    if st.get("loop") != "verify-only":
        findings += evidence(cfg, st, pr_body)
    return {"ok": not findings, "ticket": ticket, "gates": gates,
            "last_production_commit": last_prod.isoformat() if last_prod else None,
            "findings": findings, "exceptions": exceptions}


def audited_before(cfg, ticket: str) -> int:
    """Distinct other tickets that already have a run_audit record."""
    return len({r["ticket"] for r in signals.load(cfg) if r["type"] == "run_audit" and r["ticket"] != ticket})


def signal_detail(result: dict) -> dict:
    detail = {"ok": result["ok"], "report_only": result.get("report_only", False),
              "findings": [f"{f['check']}:{f['gate']}" for f in result.get("findings", [])]}
    if result.get("exceptions"):
        detail["exceptions"] = [f"{e['check']}:{e.get('pause') or e.get('ac')}" for e in result["exceptions"]]
    if "error" in result:
        detail["error"] = result["error"]
    return detail


def _emit(cfg, ticket: str, result: dict) -> None:
    try:
        signals.emit(cfg, "run_audit", ticket, phase="close", detail=signal_detail(result))
    except Exception as exc:  # the verdict matters more than its record
        print(f"h audit: signal not recorded ({exc})", file=sys.stderr)


def main(cfg, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="h audit", description="check a run's gate claims")
    parser.add_argument("ticket")
    parser.add_argument("--pr-body", required=True, help="the PR body draft, as a file, or - for stdin")
    parser.add_argument("--base", default=None)
    parser.add_argument("--report-only", action="store_true")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2
    try:
        st = state_mod.read(cfg, args.ticket)
        if st is None or st.get("status") == "draft":  # before reading stdin, which may never close
            raise AuditError(f"no armed state for {args.ticket}")
        body = review.read_input(args.pr_body)
        result = audit(cfg, args.ticket, body, args.base)
    except (AuditError, OSError, state_mod.StateError, actrace.TraceError, ValueError) as exc:
        result = {"ok": False, "ticket": args.ticket, "error": str(exc)}
        print(json.dumps(result, indent=2, sort_keys=True))
        _emit(cfg, args.ticket, result)
        return 2
    warmup = settings(cfg)["warmup"]
    result["report_only"] = args.report_only or audited_before(cfg, args.ticket) < warmup
    if result["report_only"] and not args.report_only:
        result["note"] = f"warm-up: report-only until {warmup} tickets have been audited"
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))
    _emit(cfg, args.ticket, result)
    return 0 if result["ok"] or result["report_only"] else 1
