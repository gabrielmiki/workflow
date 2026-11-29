"""Single writer for the ticket state at ``.harness/run/state/<ID>.json``.

``allowed_paths`` and the AC list in machine-readable form: written once when the scope is
approved, read by the guard on every write and by G0 when the loop decides it is finished.

This is the *only* writer. ``.harness/**`` is Tier B, so no write tool can touch the state
while a ticket is armed; the only way in is this module over Bash, which makes every field
attributable to a validated code path rather than to a model editing its own constraints.

A scope expansion (amendment) must be:

* **justified**: a reason of real length (``caps.amend_reason_min_chars``);
* **budgeted**: ``caps.amendments`` per run; globs fixing one break (``--break``) share a slot;
* **unable to reach the denylist**: the glob is tested against samples of every denied path;
* **mirrored into the handoff**: the state is gitignored scaffolding, the handoff is what a
  human reads and reviews.

``init`` also writes the active-ticket pointer, and ``release`` clears it, so the pointer has
one writer too.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import clock
import proc
import receipt as receipt_mod
import scope
import signals

VALID_STATUSES = frozenset({"draft", "in_progress", "paused", "aborted", "in_review", "done"})
#: A ticket in one of these is finished; in any other it is live: its scope still holds back
#: colliding fleet work, armed or not.
TERMINAL_STATUSES = frozenset({"done", "aborted"})

#: ``done`` is reachable only from ``in_review``, so nothing is finished without review.
#: ``aborted`` resumes into ``in_review`` only when it was entered from there.
TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"aborted"}),  # only `init` (the approval) arms it
    "in_progress": frozenset({"paused", "aborted", "in_review"}),
    "paused": frozenset({"in_progress", "aborted"}),
    "aborted": frozenset({"in_progress", "in_review"}),
    "in_review": frozenset({"aborted", "done"}),
    "done": frozenset(),
}
AMENDMENT_HEADING = "## allowed_paths amendments"
_ROOT_NAME = re.compile(r"^[A-Za-z0-9._*?-]+$")
_BREAK_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")



class StateError(ValueError):
    """The operation would put the ticket state into an untrustworthy shape."""


def state_path(cfg, ticket: str, root: Path | str | None = None) -> Path:
    """Where the ticket's state lives; under ``root`` for another checkout of the same layout."""
    if not cfg.is_ticket(ticket):
        raise StateError(f"{ticket!r} does not match project.ticket_pattern")
    folder = cfg.state_dir if root is None else Path(root) / cfg.state_dir.relative_to(cfg.root)
    return folder / f"{ticket}.json"


def read(cfg, ticket: str, root: Path | str | None = None) -> dict | None:
    path = state_path(cfg, ticket, root)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _write(cfg, state: dict) -> dict:
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    state_path(cfg, state["ticket"]).write_text(
        json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )
    return state


def _require(cfg, ticket: str) -> dict:
    state = read(cfg, ticket)
    if state is None:
        raise StateError(f"no state for {ticket}: run `h state init` first")
    return state


def _is_existing_root_file(cfg, pattern: str) -> bool:
    """A bare name glob (``justfile``, ``.env.*.template``) that matches a file at the root."""
    return bool(_ROOT_NAME.match(pattern)) and any(p.is_file() for p in cfg.root.glob(pattern))


def _validate_glob(cfg, pattern: str, *, label: str) -> str:
    pattern = (pattern or "").strip()
    if not pattern:
        raise StateError(f"{label} must not be empty")
    reached = scope.reaches_deny(pattern, cfg.deny_all)
    if reached is not None:
        raise StateError(
            f"{label} {pattern!r} reaches the denylist (e.g. {reached!r}). "
            "Foundation and harness paths are never in scope for a ticket run."
        )
    if "/" not in pattern and not _is_existing_root_file(cfg, pattern):
        raise StateError(
            f"{label} {pattern!r} is not a concrete path glob "
            "(globs such as 'src/auth/**', never 'the relevant files')"
        )
    return pattern


def draft(cfg, ticket: str, area: str, handoff: str) -> dict:
    """Register a ticket before its approval, so reviewer verdicts on the draft ACs can be filed.

    A draft has no scope and no ACs, and ``draft`` is not an armed status: the guard stays inert.
    ``init`` (the approval) keeps its verdicts and start time. It also writes the active pointer,
    which the SubagentStop hook follows.
    """
    if not handoff:
        raise StateError("a draft needs the --handoff path of its DRAFT skeleton")
    if cfg.areas and area not in cfg.areas:
        raise StateError(f"area {area!r} is not one of {sorted(cfg.areas)}")
    prior = read(cfg, ticket)
    if prior is not None and prior.get("status") != "draft":
        raise StateError(f"{ticket} is already {prior.get('status')}; a draft comes before `h state init`")
    active = active_ticket(cfg)
    if active and active != ticket:
        other = read(cfg, active)
        if other and other.get("status") in scope.ARMED_STATUSES:
            raise StateError(f"{active} is still armed ({other['status']}); release it first")
    prior = prior or {}
    now = clock.stamp()
    state = _write(cfg, {
        "ticket": ticket,
        "area": area,
        "loop": (cfg.areas.get(area) or {}).get("loop", "tdd"),
        "status": "draft",
        "phase": "normalize",
        "created_at": prior.get("created_at") or now,
        "started_at": prior.get("started_at") or now,
        "phase_history": prior.get("phase_history") or [{"phase": "normalize", "at": now}],
        "status_changed_at": now,
        "handoff": handoff,
        "allowed_paths": [],
        "acceptance_criteria": [],
        "amendments": [],
        "counters": {"amendments": 0, "eval_iterations": 0, "ac_iterations": {}, "commit_refusals": {}},
        "gates": {},
        "verdicts": prior.get("verdicts") or [],
    })
    cfg.active_ptr.parent.mkdir(parents=True, exist_ok=True)
    cfg.active_ptr.write_text(ticket + "\n", encoding="utf-8")
    if not prior:
        _phase_signal(cfg, ticket, None, "normalize")
    return state


def _split(spec: str, flag: str) -> tuple[str, str]:
    ac, sep, value = spec.partition("=")
    if not sep or not ac.strip() or not value.strip():
        raise StateError(f"{flag} {spec!r} must read AC-NN=<value>")
    return ac.strip(), value.strip()


def parse_acs(cfg, ac_specs: list[str], reason_specs: list[str]) -> tuple[list[str], dict | None, dict]:
    """``--ac AC-NN[=<route>]`` and ``--route-reason AC-NN=<why>`` → (ids, routes or None, reasons).

    With ``[runtime]`` configured every AC needs a route. Without it G1 is N/A, so routes are
    optional, but all-or-none, and ``probe`` is refused: there is nothing to probe with.
    """
    ids, routes = [], {}
    for spec in ac_specs:
        ac, route = _split(spec, "--ac") if "=" in spec else (spec.strip(), None)
        if ac in ids:
            raise StateError(f"{ac} is declared twice")
        ids.append(ac)
        if route is not None:
            routes[ac] = route
    reasons = dict(_split(spec, "--route-reason") for spec in reason_specs)
    runtime = "runtime" in cfg.raw
    if not routes and not reasons and not runtime:
        return ids, None, {}
    import proofs  # it records gates through this module

    problem = proofs.declaration_error(ids, routes, reasons, runtime)
    if problem:
        raise StateError(problem)
    return ids, routes, reasons


def init(cfg, ticket: str, area: str, allowed_paths: list[str], acs: list[str], handoff: str | None = None,
         proof_routes: dict | None = None, route_reasons: dict | None = None) -> dict:
    """Create the state file and point the active pointer at it. This arms the guard.

    ``proof_routes`` (from :func:`parse_acs`) is recorded as given; a state without routes is
    judged at G1 as before: every AC by ``probe``.
    """
    if not allowed_paths:
        raise StateError("allowed_paths must list at least one glob")
    if not acs:
        raise StateError("acceptance criteria must list at least one AC-NN")
    for ac in acs:
        if not re.fullmatch(r"AC-\d{2}", ac):
            raise StateError(f"acceptance criterion id {ac!r} must look like AC-01")
    if cfg.areas and area not in cfg.areas:
        raise StateError(f"area {area!r} is not one of {sorted(cfg.areas)}")
    paths = [_validate_glob(cfg, p, label="allowed_paths entry") for p in allowed_paths]

    active = active_ticket(cfg)
    if active and active != ticket:
        other = read(cfg, active)
        if other and other.get("status") in scope.ARMED_STATUSES:
            raise StateError(f"{active} is still armed ({other['status']}); release it first")

    loop = (cfg.areas.get(area) or {}).get("loop", "tdd")
    # A re-init (re-scope, an added AC) rewrites the state, but the run did not restart: keep
    # when it began and its phase history, or run duration is lost.
    prior = read(cfg, ticket) or {}
    started_at = prior.get("started_at") or prior.get("created_at") or clock.stamp()
    history = list(prior.get("phase_history") or [])
    if not history or history[-1].get("phase") != "normalize":
        history.append({"phase": "normalize", "at": clock.stamp()})
    state = _write(
        cfg,
        {
            "ticket": ticket,
            "area": area,
            "loop": loop,
            "status": "in_progress",
            "phase": "normalize",
            "created_at": clock.stamp(),
            "started_at": started_at,
            "phase_history": history,
            "status_changed_at": clock.stamp(),
            "handoff": handoff,
            "allowed_paths": paths,
            "acceptance_criteria": list(acs),
            **({"proof_routes": dict(proof_routes), "route_reasons": dict(route_reasons or {})}
               if proof_routes is not None else {}),
            "amendments": [],
            "counters": {"amendments": 0, "eval_iterations": 0, "ac_iterations": {}, "commit_refusals": {}},
            "gates": {},
            # A draft's verdicts were given on the ACs being approved now: keep them.
            "verdicts": list(prior.get("verdicts") or []) if prior.get("status") == "draft" else [],
        },
    )
    cfg.active_ptr.parent.mkdir(parents=True, exist_ok=True)
    cfg.active_ptr.write_text(ticket + "\n", encoding="utf-8")
    if prior.get("phase") != "normalize":
        _phase_signal(cfg, ticket, prior.get("phase"), "normalize")
    return state


def _phase_signal(cfg, ticket: str, previous: str | None, phase: str) -> None:
    try:
        signals.emit(cfg, "phase", ticket, phase=phase, detail={"from": previous, "to": phase})
    except Exception as exc:  # telemetry never blocks the run
        print(f"h state: could not record phase signal ({exc})", file=sys.stderr)


def active_ticket(cfg) -> str | None:
    if not cfg.active_ptr.is_file():
        return None
    return cfg.find_ticket(cfg.active_ptr.read_text(encoding="utf-8"))


def release(cfg, ticket: str) -> bool:
    """Clear the active pointer if it names ``ticket``. Returns whether it did."""
    if active_ticket(cfg) != ticket:
        return False
    cfg.active_ptr.unlink()
    return True


def _mirror_to_handoff(cfg, state: dict, entry: dict) -> bool:
    handoff = state.get("handoff")
    if not handoff:
        return False
    path = Path(handoff)
    if not path.is_absolute():
        path = cfg.root / path
    if not path.is_file():
        return False
    brk = f" [break {entry['break']}]" if entry.get("break") else ""
    row = (
        f"- `{entry['glob']}`{brk} — {entry['reason']} "
        f"_(requested by {entry.get('agent_id') or 'main session'} at {entry['at']})_\n"
    )
    body = path.read_text(encoding="utf-8")
    if AMENDMENT_HEADING in body:
        head, _, tail = body.partition(AMENDMENT_HEADING)
        lines = tail.split("\n")
        cut = next((i for i, line in enumerate(lines[1:], start=1) if line.startswith("## ")), len(lines))
        rebuilt = "\n".join(lines[:cut]).rstrip("\n") + "\n" + row + "\n" + "\n".join(lines[cut:])
        body = head + AMENDMENT_HEADING + rebuilt
    else:
        body = body.rstrip("\n") + "\n\n" + AMENDMENT_HEADING + "\n" + row
    path.write_text(body, encoding="utf-8")
    return True


def _resolve_matching_block(cfg, ticket: str, pattern: str) -> None:
    """Link this amendment back to the block that provoked it. Best effort."""
    try:
        compiled = scope.glob_to_re(pattern)
        for record in reversed(signals.load(cfg)):
            if (
                record.get("type") == "scope_block"
                and record.get("ticket") == ticket
                and record.get("resolved") is None
                and compiled.match(record.get("detail", {}).get("path", ""))
            ):
                signals.resolve(cfg, record["id"], "amended")
                return
    except Exception:
        return


def amend(cfg, ticket: str, glob: str, reason: str, agent_id: str | None = None, break_id: str | None = None) -> dict:
    """Widen the ticket's scope, with justification, budget and an audit trail."""
    state = _require(cfg, ticket)
    if break_id is not None and not _BREAK_RE.match(break_id):
        raise StateError(f"break id {break_id!r} must be a short token such as 'B1'")
    reason = (reason or "").strip()
    min_chars = cfg.caps["amend_reason_min_chars"]
    if len(reason) < min_chars:
        raise StateError(
            f"reason must be at least {min_chars} characters: name the AC that needs this "
            "path and why the original scope could not have known"
        )
    glob = _validate_glob(cfg, glob, label="amendment glob")

    existing = next((a for a in state["amendments"] if a["glob"] == glob), None)
    if existing is not None:
        return {"amendment": existing, "mirrored": False, "duplicate": True}

    cap = cfg.caps["amendments"]
    paid = break_id is not None and any(a.get("break") == break_id for a in state["amendments"])
    if not paid and state["counters"]["amendments"] >= cap:
        raise StateError(
            f"amendment budget exhausted ({cap}/{cap}). This many expansions means the "
            "ticket was scoped wrong: stop and re-scope."
        )

    entry = {"glob": glob, "reason": reason, "agent_id": agent_id, "at": clock.stamp()}
    if break_id is not None:
        entry["break"] = break_id
    state["amendments"].append(entry)
    if not paid:
        state["counters"]["amendments"] += 1
    _write(cfg, state)

    mirrored = _mirror_to_handoff(cfg, state, entry)
    signals.emit(
        cfg,
        "scope_amendment",
        ticket,
        phase=state.get("phase"),
        detail={
            "glob": glob,
            "reason": reason,
            "agent_id": agent_id or "",
            "mirrored": mirrored,
            "used": state["counters"]["amendments"],
            "break": break_id or "",
        },
    )
    _resolve_matching_block(cfg, ticket, glob)
    return {"amendment": entry, "mirrored": mirrored, "duplicate": False}


def _audit_problem(cfg, ticket: str) -> str | None:
    """Why the ticket has no passing ``h audit`` at the checked-out commit, or ``None``.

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


def set_status(cfg, ticket: str, status: str, reason: str | None = None,
               human_override: str | None = None) -> dict:
    """Move the ticket along :data:`TRANSITIONS`, once the target status's preconditions hold
    (ADR-0003 in the workbench):

    * ``in_progress -> in_review``: a passing ``h audit`` at the checked-out commit;
    * ``-> done``: a merged review receipt (``h review finalize``), or ``human_override``, the
      human's reason for recording a merge without one, which is kept and signalled. With a merged
      receipt the override is refused: it would record a bypass that did not happen.
    """
    state = _require(cfg, ticket)
    if status not in VALID_STATUSES:
        raise StateError(f"unknown status {status!r}; expected one of {sorted(VALID_STATUSES)}")
    current = state.get("status", "in_progress")
    if status == current:
        return state
    if status not in TRANSITIONS.get(current, frozenset()):
        hint = " (done is reachable only from in_review: run /ticket-pr-review)" if status == "done" else ""
        raise StateError(f"{ticket}: {current} -> {status} is not an allowed transition{hint}")
    if current == "aborted" and state.get("aborted_from") == "draft":
        raise StateError(f"{ticket}: this run aborted before its approval and has no scope; "
                         "re-run /ticket-normalize")
    if current == "aborted" and status == "in_review" and state.get("aborted_from") != "in_review":
        raise StateError(
            f"{ticket}: aborted -> in_review only resumes a blocked review; this abort "
            "happened during implementation, so resume with in_progress"
        )
    if current == "in_progress" and status == "in_review":
        problem = _audit_problem(cfg, ticket)
        if problem:
            raise StateError(f"{ticket}: in_review needs a passing h audit at HEAD, and {problem}. "
                             f"Run h audit {ticket} --pr-body <file> (/ticket-close)")
    override = (human_override or "").strip()
    if human_override is not None and (status != "done" or not override):
        raise StateError("--human-override is for done only, with the human's reason")
    merged = receipt_mod.reached(receipt_mod.of(state), receipt_mod.MERGED)
    if status == "done" and merged and override:
        raise StateError(f"{ticket}: the review is merged, so done needs no --human-override; drop it")
    if status == "done" and not merged:
        if not override:
            raise StateError(f"{ticket}: done needs a merged review: h review finalize {ticket}. Only the "
                             "human records a merge without one")
        state["status_override"] = override
    if status == "aborted":
        state["aborted_from"] = current
    state["status"] = status
    state["status_changed_at"] = clock.stamp()
    if reason:
        state["abort_reason" if status == "aborted" else "status_reason"] = reason
    _write(cfg, state)
    if status == "aborted":
        signals.emit(cfg, "abort", ticket, phase=state.get("phase"), detail={"reason": reason or ""})
    if override:
        signals.emit(cfg, "status_override", ticket, phase=state.get("phase"),
                     detail={"status": status, "reason": override})
    return state


def set_phase(cfg, ticket: str, phase: str) -> dict:
    """Record the running phase, with a timestamped history and a ``phase`` signal.

    The history makes minutes per phase computable; the signal carries the same transition
    into the store the retro reads. Setting the phase it already has changes nothing.
    """
    state = _require(cfg, ticket)
    previous = state.get("phase")
    if previous == phase:
        return state
    state["phase"] = phase
    state.setdefault("phase_history", []).append({"phase": phase, "at": clock.stamp()})
    _write(cfg, state)
    _phase_signal(cfg, ticket, previous, phase)
    return state


def bump(cfg, ticket: str, counter: str, key: str | None = None, by: int = 1) -> dict:
    state = _require(cfg, ticket)
    counters = state["counters"]
    if key is not None:
        bucket = counters.setdefault(counter, {})
        bucket[key] = bucket.get(key, 0) + by
    else:
        counters[counter] = counters.get(counter, 0) + by
    return _write(cfg, state)


def record_gate(cfg, ticket: str, gate: str, result: dict) -> dict:
    """Latest outcome of a mechanical gate (G0, RED, G0-scope, …), written by the gate itself."""
    state = _require(cfg, ticket)
    state.setdefault("gates", {})[gate] = {**result, "phase": state.get("phase"), "at": clock.stamp()}
    return _write(cfg, state)


def record_verdict(cfg, ticket: str, agent: str, digest: str, verdict=None, via: str = "file") -> bool:
    """Record a filed review verdict. Idempotent on (agent, phase, hash). Returns whether it was new.

    ``via`` is how it got in: ``hook`` (the SubagentStop hook, from the agent's own transcript)
    or ``file`` (``h verdict file``, the manual fallback). The run audit trusts only ``hook`` for G1.
    """
    state = _require(cfg, ticket)
    verdicts = state.setdefault("verdicts", [])
    phase = state.get("phase")
    if any(v["agent"] == agent and v.get("phase") == phase and v["hash"] == digest for v in verdicts):
        return False
    entry = {"agent": agent, "phase": phase, "hash": digest, "at": clock.stamp(), "via": via}
    if isinstance(verdict, (str, int, float, bool)):
        entry["verdict"] = verdict
    verdicts.append(entry)
    _write(cfg, state)
    return True


def record_review(cfg, ticket: str, receipt: dict) -> dict:
    """Store the cross-family review receipt (written by ``h review`` only)."""
    state = _require(cfg, ticket)
    if not isinstance(receipt, dict):
        raise StateError("review receipt must be a JSON object")
    state["review"] = receipt
    return _write(cfg, state)


def expect(cfg, ticket: str, status: str) -> bool:
    state = read(cfg, ticket)
    return state is not None and state.get("status") == status


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="h state", description="single writer of ticket state")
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
    p = sub.add_parser("set-status", help="in_progress | paused | aborted | in_review | done")
    p.add_argument("ticket")
    p.add_argument("--status", required=True)
    p.add_argument("--reason", default=None)
    p.add_argument("--human-override", dest="human_override", default=None, metavar="WHY",
                   help="done without a merged review: the human's own record of a merge, with why")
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
            acs, routes, reasons = parse_acs(cfg, args.ac, args.route_reason)
            st = init(cfg, args.ticket, args.area, args.allowed_path, acs, handoff=args.handoff,
                      proof_routes=routes, route_reasons=reasons)
            print(f"armed {st['ticket']} ({st['loop']}): {len(st['allowed_paths'])} allowed_paths, "
                  f"{len(st['acceptance_criteria'])} ACs")
            if routes:
                print("proof routes: " + ", ".join(f"{ac}={routes[ac]}" for ac in acs))
        elif args.cmd == "draft":
            draft(cfg, args.ticket, args.area, args.handoff)
            print(f"{args.ticket}: draft (not armed); reviewer verdicts are filed to {args.handoff}")
        elif args.cmd == "show":
            ticket = args.ticket or active_ticket(cfg)
            if not ticket:
                print("no active ticket", file=sys.stderr)
                return 1
            print(json.dumps(read(cfg, ticket), indent=2, sort_keys=True))
        elif args.cmd == "amend":
            res = amend(cfg, args.ticket, args.glob, args.reason, agent_id=args.agent_id, break_id=args.break_id)
            note = "already granted" if res["duplicate"] else "granted"
            mirror = "mirrored to handoff" if res["mirrored"] else "NOT mirrored (no handoff)"
            print(f"{note}: {res['amendment']['glob']} — {mirror}")
        elif args.cmd == "set-status":
            set_status(cfg, args.ticket, args.status, reason=args.reason, human_override=args.human_override)
            print(f"{args.ticket} -> {args.status}")
        elif args.cmd == "set-phase":
            set_phase(cfg, args.ticket, args.phase)
            print(f"{args.ticket} phase -> {args.phase}")
        elif args.cmd == "bump":
            print(json.dumps(bump(cfg, args.ticket, args.counter, key=args.key)["counters"], sort_keys=True))
        elif args.cmd == "expect":
            if not expect(cfg, args.ticket, args.status):
                st = read(cfg, args.ticket)
                print(f"{args.ticket}: expected {args.status}, found "
                      f"{st.get('status') if st else 'no state'}", file=sys.stderr)
                return 1
            print(f"{args.ticket} is {args.status}")
        elif args.cmd == "release":
            print(f"released {args.ticket}" if release(cfg, args.ticket) else f"{args.ticket} was not active")
        else:
            ticket = active_ticket(cfg)
            if not ticket:
                return 1
            print(ticket)
    except (StateError, signals.SignalError, OSError, json.JSONDecodeError) as exc:
        print(f"h state: {exc}", file=sys.stderr)
        return 2
    return 0
