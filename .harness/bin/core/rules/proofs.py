"""Proof routes: how G1 proves each AC, and whether its verdict did.

One module from the declaration to the judgement:

* **declare** (at ``h state init``): each AC gets a route, :data:`ROUTES`;
  :func:`declaration_error` checks them;
* **record** (the SubagentStop hook): :func:`summarize_verdict` turns the runtime-evaluator's
  verdict into the fields this module later reads: each AC's status, the evidence sources,
  and per AC the route it was judged by with its own sources;
* **judge** (the run audit at close): :func:`judge` reads the evaluator's last verdict and says
  what is missing, red, stale or unproven, and what the human accepted.

Routes: ``probe`` (the running app, through ``[runtime] probe``); ``pin+mutant`` (a static pin
or a test-only seam, shown able to fail on a saved broken variant by ``h mutant`` and passing
in G1's own run); ``none``
(nothing: the human accepts the gap, with a written reason). "Can a test be written?"
(normalize) and "can G1 observe it?" are two questions; the route answers the second before
the code exists.
"""

from __future__ import annotations

import datetime

from core.tools import clock
from core.rules import pause as pause_mod

#: The proof gate's name; ``gates.G1`` is this.
G1 = "G1"
EVALUATOR = "runtime-evaluator"
ROUTES = ("probe", "pin+mutant", "none")
#: A reason must say what cannot be observed and what would make it observable.
MIN_REASON_CHARS = 20
#: The evidence sources each route needs in the AC's own result. A pin needs its own test run in
#: G1 as well as the mutant: a ``killed`` record shows the pin as it was then, and a later change to
#: the test is no production commit, so it would not make that record stale.
ROUTE_EVIDENCE = {"probe": {"probe"}, "pin+mutant": {"test", "mutant"}}


def declaration_error(ids: list[str], routes: dict, reasons: dict, runtime: bool) -> str | None:
    """Why a ticket's declared routes cannot be armed, or ``None``.

    With ``[runtime]`` configured (``runtime``) every AC needs a route; without it G1 is N/A and
    ``probe`` is refused: there is nothing to probe with.
    """
    for ac in ids:
        route = routes.get(ac)
        if route is None:
            return f"{ac} has no proof route: write --ac {ac}=<route>, one of {', '.join(ROUTES)}"
        if route not in ROUTES:
            return f"{ac}: unknown proof route {route!r} (one of {', '.join(ROUTES)})"
        if route == "probe" and not runtime:
            return f"{ac}: route probe needs [runtime] probe in config; use pin+mutant or none"
        if route == "none" and len(reasons.get(ac, "")) < MIN_REASON_CHARS:
            return (f"{ac}: route none needs --route-reason {ac}='<what cannot be observed, and what would make "
                    f"it observable>' (at least {MIN_REASON_CHARS} characters)")
    for ac in reasons:
        if ac not in ids:
            return f"--route-reason given for {ac}, which is not an AC of this ticket"
        if routes.get(ac) != "none":
            return f"--route-reason given for {ac}, whose route is not none"
    return None


def summarize_verdict(obj: dict) -> dict:
    """What :func:`judge` needs of G1's verdict, for its ``agent_verdict`` signal. An AC result with
    no ``route`` gets no ``ac_routes`` entry: the record never invents one."""
    results = obj.get("ac_results")
    results = [r for r in results if isinstance(r, dict)] if isinstance(results, list) else []
    sources, routes = set(), {}
    for result in results:
        evidence = result.get("evidence")
        own = {str(e["source"]) for e in (evidence if isinstance(evidence, list) else [])
               if isinstance(e, dict) and e.get("source")}
        sources |= own
        if result.get("ac") and result.get("route"):
            routes[str(result["ac"])] = {"route": str(result["route"]), "sources": sorted(own)}
    return {"evidence_sources": sorted(sources),
            "ac_status": {str(r["ac"]): str(r.get("status")) for r in results if r.get("ac")},
            "ac_routes": routes}


def verdicts(ticket: str, records: list[dict]) -> list[dict]:
    """The evaluator's verdicts as the SubagentStop hook recorded them, oldest first."""
    out = [r for r in records if r["type"] == "agent_verdict" and r["ticket"] == ticket
           and (r.get("detail") or {}).get("agent_type") == EVALUATOR]
    return sorted(out, key=lambda r: r["at"])


def g1_exception(ticket: str, records: list[dict], after: str) -> str | None:
    """The answered G1 pause, asked after the verdict, by which the human let a BLOCKED G1 go on."""
    mine = pause_mod.of(records, ticket)
    answered = pause_mod.answers(mine)
    pauses = [r for r in mine if r.get("phase") == "g1" and r["at"] >= after and r["id"] in answered]
    return pauses[-1]["id"] if pauses else None


def _when(rec: dict | None) -> datetime.datetime:
    """When a run was recorded; one with no time counts as the oldest possible (as ``gates.when``)."""
    stamp = (rec or {}).get("at")
    return clock.parse(stamp) if stamp else clock.EPOCH


def unproven(ac: str, declared: str, status: str | None, reported: dict | None, mutant: dict | None,
             since: datetime.datetime | None) -> str | None:
    """Why ``ac`` is not proven by its ``declared`` route in a PASS verdict, or ``None``.

    ``mutant`` is the AC's last ``h mutant`` run from the gate ledger, or ``None``.
    """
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
        rec = mutant or {}
        if rec.get("result") != "killed":
            return f"{ac}: no killed result from h mutant in the state"
        if since is not None and _when(rec) < since:
            return f"{ac}: the h mutant run is older than the last production commit"
    return None


def judge(st: dict, records: list[dict], *, runtime: dict, prepare: dict | None, mutants: dict,
          last_prod: datetime.datetime | None, has_prod: bool) -> tuple[list[dict], list[dict]]:
    """G1 at close: ``(findings, exceptions)`` from the evaluator's last hook-recorded verdict.

    Reads no file: the caller passes the ``[runtime]`` config, the last ``G1-prepare`` run and,
    per AC, the last ``h mutant`` run (``mutants``), all from the gate ledger.
    """
    findings: list[dict] = []
    exceptions: list[dict] = []
    ticket = st["ticket"]
    found = verdicts(ticket, records)
    if not found:
        findings.append({"check": "gate_not_run", "gate": G1,
                         "detail": "no runtime-evaluator verdict recorded by the SubagentStop hook "
                                   "(h verdict file does not count)"})
        return findings, exceptions
    last = found[-1]
    detail = last.get("detail") or {}
    verdict = str(detail.get("verdict"))
    at = _when(last)
    if runtime.get("up") or runtime.get("prepare"):
        prep = prepare or {}
        if not prep.get("ok") or _when(prep) > at:
            findings.append({"check": "prepare_missing", "gate": G1,
                             "detail": "no green `h gate prepare` before the G1 verdict"})
    if last_prod is not None and at < last_prod:
        findings.append({"check": "gate_stale", "gate": G1,
                         "detail": f"verdict {last['at']} is older than the last production commit"})
    if verdict != "PASS":
        pause = g1_exception(ticket, records, last["at"]) if verdict == "BLOCKED" else None
        if pause:
            exceptions.append({"check": "g1_exception", "gate": G1, "pause": pause,
                               "detail": f"G1 is BLOCKED; a human let the run go on (pause {pause}). "
                                         "Report it as BLOCKED with that exception, never as PASS"})
        else:
            findings.append({"check": "gate_red", "gate": G1, "detail": f"the last verdict is {verdict}"})
        return findings, exceptions
    routes = st.get("proof_routes")
    if routes:
        reported, statuses = detail.get("ac_routes") or {}, detail.get("ac_status") or {}
        problems = [p for ac, route in sorted(routes.items())
                    if (p := unproven(ac, route, statuses.get(ac), reported.get(ac), mutants.get(ac), last_prod))]
        if problems:
            findings.append({"check": "g1_not_by_route", "gate": G1, "detail": "; ".join(problems)})
            return findings, exceptions
        reasons = st.get("route_reasons") or {}
        exceptions += [{"check": "accepted_gap", "gate": G1, "ac": ac,
                        "detail": f"{ac} has no proof, accepted at the AC approval: {reasons.get(ac, '?')}"}
                       for ac, route in sorted(routes.items()) if route == "none"]
    elif has_prod and "probe" not in (detail.get("evidence_sources") or []):
        findings.append({"check": "g1_no_probe", "gate": G1,
                         "detail": "PASS on test evidence only, although production code changed"})
    return findings, exceptions
