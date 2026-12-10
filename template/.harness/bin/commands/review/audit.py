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
import json
import re
import sys

from commands.gates import actrace
from core.tools import clock
from core.rules import gates
from core.tools import proc
from core.rules import production
from core.rules import proofs
from core.rules import scope
from core.records import signals
from core.records import state as state_mod

_ROW = re.compile(r"^\|\s*(AC-\d{2})\s*\|(.*)$")
_CODE = re.compile(r"`([^`\s]+)`")


class AuditError(RuntimeError):
    """The run cannot be audited at all. Never the same thing as a clean audit."""


def settings(cfg) -> dict:
    raw = cfg.raw.get("audit") or {}
    return {"warmup": raw.get("warmup", 3)}


def evidence(cfg, st: dict, pr_body: str) -> list[dict]:
    claimed = set()
    for line in pr_body.splitlines():
        row = _ROW.match(line.strip())
        if row:
            claimed |= {(row.group(1), path.split("::")[0]) for path in _CODE.findall(row.group(2))}
    if not claimed:
        return [{"check": "evidence_missing", "gate": gates.G0,
                 "detail": "the PR body has no AC↦test table (rows `| AC-NN | `path/to/test` |`)"}]
    found, _ = actrace.scan(cfg, st["ticket"], scope.globs(st))
    real = {(ac, e["file"]) for ac, entries in found.items() for e in entries}
    if claimed == real:
        return []

    def show(rows):
        return ", ".join(f"{ac} {f}" for ac, f in sorted(rows)) or "none"

    return [{"check": "evidence_mismatch", "gate": gates.G0,
             "detail": f"in the PR body, not in the suite: {show(claimed - real)}; "
                       f"in the suite, not in the PR body: {show(real - claimed)}"}]


def audit(cfg, ticket: str, pr_body: str, base: str | None = None) -> dict:
    st = state_mod.read(cfg, ticket)
    if st is None or st.get("status") == "draft":
        raise AuditError(f"no armed state for {ticket}")
    try:
        last_prod = production.last_commit(cfg, proc.commits(cfg.root, base or proc.default_base(cfg)))
    except proc.GitError as exc:
        raise AuditError(str(exc)) from None
    records = signals.load(cfg)
    findings: list[dict] = []
    exceptions: list[dict] = []
    recorded = {}
    for gate in gates.required(cfg, st):
        if gate == gates.G1:
            mutants = {ac: gates.last(st, gates.key(gates.MUTANT, ac)) for ac in st.get("proof_routes") or {}}
            found, excepted = proofs.judge(st, records, runtime=cfg.raw.get("runtime") or {},
                                           prepare=gates.last(st, gates.G1_PREPARE), mutants=mutants,
                                           last_prod=last_prod, has_prod=last_prod is not None)
            findings += found
            exceptions += excepted
            continue
        recorded[gate] = gates.last(st, gate)
        findings += [{"check": check, "gate": gate, "detail": detail}
                     for check, detail in gates.problems(st, gate, last_prod)]
    if st.get("loop") != "verify-only":
        findings += evidence(cfg, st, pr_body)
    return {"ok": not findings, "ticket": ticket, "gates": recorded,
            "last_production_commit": last_prod.isoformat() if last_prod else None,
            "findings": findings, "exceptions": exceptions}


def audited_before(cfg, ticket: str) -> int:
    """Distinct other tickets that already have a run_audit record."""
    return len({r["ticket"] for r in signals.load(cfg) if r["type"] == "run_audit" and r["ticket"] != ticket})


def not_passing(cfg, ticket: str) -> str | None:
    """Why the ticket has no passing ``h audit`` at the checked-out commit, or ``None``; reads the
    ``run_audit`` record :func:`signal_detail` writes.

    Passing: clean, or report-only in the warm-up; a ``--report-only`` the caller asked for does
    not count. Outside a git checkout there is no commit to compare with.
    """
    audits = [r for r in signals.load(cfg) if r["type"] == "run_audit" and r["ticket"] == ticket]
    if not audits:
        return "no h audit has run for it"
    detail = audits[-1].get("detail") or {}
    if not (detail.get("ok") or (detail.get("report_only") and not detail.get("forced"))):
        why = detail.get("error") or ", ".join(detail.get("findings") or []) or "forced report-only"
        return f"its last h audit did not pass ({why})"
    head = proc.head(cfg.root)
    if head is not None and detail.get("head") != head:
        return f"its last h audit ran on {str(detail.get('head'))[:12]}, not on HEAD {head[:12]}"
    return None


def signal_detail(result: dict) -> dict:
    detail = {"ok": result["ok"], "report_only": result.get("report_only", False),
              "forced": result.get("forced", False), "head": result.get("head"),
              "findings": [f"{f['check']}:{f['gate']}" for f in result.get("findings", [])]}
    if result.get("exceptions"):
        detail["exceptions"] = [f"{e['check']}:{e.get('pause') or e.get('ac')}" for e in result["exceptions"]]
    if "error" in result:
        detail["error"] = result["error"]
    return detail


def run(cfg, ticket: str, read_body, base: str | None = None, forced: bool = False) -> dict:
    """Audit ``ticket``, record the ``run_audit`` signal and return the record as printed.

    ``read_body()`` gives the PR body draft; it is called only once the ticket is known to be
    armed, since stdin may never close. The record carries the whole verdict: ``ok`` and the
    findings, ``report_only`` (forced by the caller, or the warm-up), ``forced``, the ``head`` it
    ran on, or the ``error`` that stopped it. :func:`not_passing` reads it back; :func:`exit_code`
    turns it into the command's exit.
    """
    try:
        st = state_mod.read(cfg, ticket)
        if st is None or st.get("status") == "draft":
            raise AuditError(f"no armed state for {ticket}")
        result = audit(cfg, ticket, read_body(), base)
    except (AuditError, OSError, state_mod.StateError, actrace.TraceError, ValueError) as exc:
        result = {"ok": False, "ticket": ticket, "error": str(exc), "head": proc.head(cfg.root)}
    else:
        warmup = settings(cfg)["warmup"]
        result["report_only"] = forced or audited_before(cfg, ticket) < warmup
        result["forced"], result["head"] = forced, proc.head(cfg.root)
        if result["report_only"] and not forced:
            result["note"] = f"warm-up: report-only until {warmup} tickets have been audited"
    signals.emit_or_warn(cfg, "h audit", "run_audit", ticket, "close", signal_detail(result))
    return result


def exit_code(result: dict) -> int:
    """``0`` clean or report-only, ``1`` findings, ``2`` could not audit (report-only never
    turns 2 into 0)."""
    if "error" in result:
        return 2
    return 0 if result["ok"] or result["report_only"] else 1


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
    result = run(cfg, args.ticket, lambda: proc.read_input(args.pr_body), args.base, args.report_only)
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))
    return exit_code(result)
