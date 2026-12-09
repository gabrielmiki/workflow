"""The gate ledger: the gates' names, recording a result, and which gates a ticket still lacks.

Every gate that runs records its latest outcome in the ticket state under one key, through
:func:`record`; the run audit asks :func:`required` and :func:`problems` instead of knowing the
keys. A name that is not a gate is refused, so a typo is an error, not a gate nobody reads.

Keys: ``G0``, ``G0-scope``, ``G0b``, ``G2``, ``security-scan``, ``G1-prepare``, ``RED``, and the
per-AC ``G0:AC-NN``, ``RED:AC-NN``, ``mutant:AC-NN``. G1 is not recorded here: its verdict is the
SubagentStop hook's ``agent_verdict`` signal, which the audit judges on its own.

Each gate must pass before the next (AGENTS.md). ``h gate full`` (G2, the expensive one) asks
:func:`prerequisites` and refuses to run on a red or stale base; the audit at close checks them all.
"""

from __future__ import annotations

import datetime
import re

import clock
import proofs
import state as state_mod

G0 = "G0"
G0_SCOPE = "G0-scope"
G0B = "G0b"
G1 = proofs.G1
G1_PREPARE = "G1-prepare"
G2 = "G2"
RED = "RED"
SECURITY = "security-scan"
MUTANT = "mutant"

_WHOLE = frozenset({G0, G0_SCOPE, G0B, G1_PREPARE, G2, RED, SECURITY})
_PER_AC = frozenset({G0, RED, MUTANT})
_AC = re.compile(r"^AC-\d{2}$")


def key(gate: str, ac: str | None = None) -> str:
    """The state key of ``gate``, or of its run for one AC (``G0``, ``RED`` and ``mutant`` only)."""
    if ac is None:
        if gate not in _WHOLE:
            raise state_mod.StateError(f"{gate!r} is not a gate (gates: {sorted(_WHOLE)})")
        return gate
    if gate not in _PER_AC or not _AC.match(ac):
        raise state_mod.StateError(f"{gate}:{ac} is not a gate (per AC: {sorted(_PER_AC)} with AC-NN)")
    return f"{gate}:{ac}"


def _known(name: str) -> str:
    gate, sep, ac = name.partition(":")
    return key(gate, ac if sep else None)


def record(cfg, ticket: str, name: str, result: dict) -> dict:
    """Record ``result`` (it carries ``ok``) as the latest run of gate ``name``."""
    return state_mod.record_gate(cfg, ticket, _known(name), result)


def last(st: dict, name: str) -> dict | None:
    """The latest recorded run of gate ``name``, or ``None``."""
    return (st.get("gates") or {}).get(_known(name))


def required(cfg, st: dict) -> list[str]:
    """The gates a ticket must pass before close, in order. G0b is not run for a verify-only
    area; G1 only when ``[runtime]`` is configured."""
    gates = [G0, G0_SCOPE]
    if st.get("loop") != "verify-only":
        gates.append(G0B)
    if "runtime" in cfg.raw:
        gates.append(G1)
    return gates + [G2]


#: How to run each gate that comes before G2, for a refusal to name. Every gate
#: :func:`prerequisites` can return has an entry (a test holds it to that).
RUN = {G0: "h trace <ID>", G0_SCOPE: "h scopecheck <ID>", G0B: "h gate g0b <ID>"}


def prerequisites(cfg, st: dict, gate: str) -> list[str]:
    """The recorded gates a ticket passes before ``gate``, in order. G1 is not one: its verdict is a
    signal, judged at close."""
    order = required(cfg, st)
    return [g for g in order[:order.index(gate)] if g != G1]


def when(rec: dict | None) -> datetime.datetime:
    """When a run was recorded; one with no time counts as the oldest possible (so it is stale)."""
    stamp = (rec or {}).get("at")
    return clock.parse(stamp) if stamp else clock.EPOCH


def problems(st: dict, name: str, since: datetime.datetime | None) -> list[tuple[str, str]]:
    """``(check, detail)`` for a recorded gate: ``gate_not_run``, ``gate_red``, ``gate_stale``
    (its run is older than ``since``, the last production commit). Empty when it is green and fresh."""
    rec = last(st, name)
    if rec is None:
        return [("gate_not_run", f"no {name} record for {st['ticket']}")]
    found = []
    if not rec.get("ok"):
        found.append(("gate_red", f"the last {name} run was red"))
    if since is not None and when(rec) < since:
        found.append(("gate_stale", f"last run {rec.get('at')} is older than the last production commit "
                                    f"{since.isoformat()}"))
    return found
