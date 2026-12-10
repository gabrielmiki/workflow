"""Asking the human: record a human pause (GLOSSARY), with the arbiter's advice or why there is none.

The record is a ``human_pause`` signal, detail ``{class, question, asked_at}`` plus the arbiter's
``arbiter`` answer or an ``arbiter_status`` (``human_only``, ``off``, ``unavailable`` with an
``arbiter_reason``). ``pause.py`` reads it back.

``h review arbitrate`` is the command. The arbiter itself is a reviewer session, run by
``review``, which passes it in as ``consult``.
"""

from __future__ import annotations

from core.tools import clock
from core.ports import forge as forge_mod
from core.rules import pause
from core.tools import scan
from core.records import signals
from core.records import state as state_mod

#: Pause classes the arbiter never sees: they are the human's by definition.
HUMAN_ONLY_CLASSES = frozenset({"merge", "foundation", "compliance", "adr"})


class PauseError(ValueError):
    """The question cannot be recorded as asked."""


def ask(cfg, ticket: str, pause_class: str, question: str, consult=None) -> tuple[dict, dict | None]:
    """Record a question for the human; return ``(record, the arbiter's answer or None)``.

    ``consult(state, question)`` is the arbiter: it returns its answer, or raises
    ``forge.BlockedError`` when it cannot give one, which is recorded and never blocks the
    question. ``None``: the arbiter is off. Human-only classes never reach it.

    The question must pass the secret/personal-data scan before anything is recorded: it goes
    into the signal store, which the chore PR commits and pushes. The agent rewords it and asks
    again.
    """
    if pause_class not in signals.PAUSE_CLASSES:
        raise PauseError(f"class {pause_class!r} not in {sorted(signals.PAUSE_CLASSES)}")
    question = question.strip()
    if not question:
        raise PauseError("the question is empty")
    leaks = scan.find(cfg, question)
    if leaks:
        raise PauseError(f"the question failed the secret/personal-data scan: {', '.join(leaks)}; "
                         "reword it, never quote the flagged text")
    st = state_mod.read(cfg, ticket)
    detail: dict = {"class": pause_class, "question": pause.cut_question(question)[0], "asked_at": clock.stamp()}
    answer = None
    if pause_class in HUMAN_ONLY_CLASSES:
        detail["arbiter_status"] = "human_only"
    elif consult is None:
        detail["arbiter_status"] = "off"
    elif st is None:
        detail["arbiter_status"] = "unavailable"
        detail["arbiter_reason"] = f"no ticket state for {ticket} (record a draft first: h state draft)"
    else:
        try:
            answer = consult(st, question)
            detail["arbiter"] = {k: v for k, v in answer.items() if k != "schema_version"}
        except forge_mod.BlockedError as exc:
            answer = None
            detail["arbiter_status"] = "unavailable"
            detail["arbiter_reason"] = str(exc)[:300]
    record = signals.emit(cfg, pause.TYPE, ticket, phase=(st or {}).get("phase"), detail=detail)
    return record, answer
