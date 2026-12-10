"""The human pause: a question only the human can answer, and later its answer (GLOSSARY).

The rules, pure: review, proofs, fleet and the retro summary read pauses only through here.
``ask.py`` records one.

* **Record**: a ``human_pause`` signal, detail ``{class, question, asked_at}`` plus the arbiter's
  ``arbiter`` answer or an ``arbiter_status`` (``human_only``, ``off``, ``unavailable`` with an
  ``arbiter_reason``).
* **Answered**: a resolution with non-empty text (``h signal resolve --ref <id> --as '<answer>'``).
  A later resolution wins; a blank one settles nothing.
* **Relayed**: the fleet lead holds an answer the worker has not recorded yet. Not answered, but
  no longer waiting on the human; the caller says which pauses are relayed.
"""

from __future__ import annotations

from core.tools import clock

TYPE = "human_pause"
#: A recorded question keeps its head and its tail: the options are at the end.
QUESTION_CHARS = 8000
QUESTION_TAIL = 2000


def cut_question(question: str) -> tuple[str, int]:
    """``question`` within ``QUESTION_CHARS``: the head and the last ``QUESTION_TAIL`` characters.

    Returns the text and how many characters were cut (0 when none). The options sit at the
    end of a question, so a plain head cut would drop the one part the human must see.
    """
    if len(question) <= QUESTION_CHARS:
        return question, 0
    cut = len(question) - QUESTION_CHARS
    marker = f"\n… [{cut} characters cut] …\n"
    head = QUESTION_CHARS - QUESTION_TAIL - len(marker)
    return question[:head] + marker + question[-QUESTION_TAIL:], cut


def is_answer(text) -> bool:
    """Whether a resolution's text answers a question: a blank one settles nothing."""
    return isinstance(text, str) and bool(text.strip())


def of(records: list[dict], ticket: str) -> list[dict]:
    """The ticket's pauses, in the order given."""
    return [r for r in records if r["type"] == TYPE and r.get("ticket") == ticket]


def answers(records: list[dict]) -> dict[str, dict]:
    """``{pause id: {text, at, id}}`` for each answered pause among ``records``; ``id`` is the
    answering resolution's record id (``None`` in folded records, which keep only the answer).

    Takes records as ``signals.read`` gives them (resolutions as records of their own) or as
    ``signals.load`` does (folded into ``resolved``). A later resolution wins.
    """
    ids = {r["id"] for r in records if r["type"] == TYPE}
    out: dict[str, dict] = {}
    for rec in records:
        if rec["type"] == "resolution":
            detail = rec.get("detail") or {}
            ref, text, at, rid = detail.get("ref"), detail.get("resolution"), rec.get("at"), rec.get("id")
        elif rec["type"] == TYPE and "resolved" in rec:
            ref, text, at, rid = rec["id"], rec["resolved"], rec.get("resolved_at"), None
        else:
            continue
        if ref not in ids:
            continue
        if is_answer(text):
            out[ref] = {"text": text, "at": at, "id": rid}
        else:
            out.pop(ref, None)
    return out


def waits(records: list[dict]) -> dict[str, float]:
    """``{pause id: seconds}`` from each answered pause's question to its answer, the human's time.
    Takes records as :func:`answers` does; a pause or answer with no readable time has no wait."""
    asked = {r["id"]: r.get("at") for r in records if r["type"] == TYPE}
    out: dict[str, float] = {}
    for ref, answer in answers(records).items():
        try:
            out[ref] = (clock.parse(answer["at"]) - clock.parse(asked[ref])).total_seconds()
        except (TypeError, ValueError, AttributeError):
            continue
    return out


def spans(records: list[dict], ticket: str) -> list[tuple[str, str | None]]:
    """``(asked, answered)`` for each of the ticket's pauses that has a time, in the order given;
    ``answered`` is ``None`` while the pause is open (or its answer has no time).
    Takes records as :func:`answers` does."""
    got = answers(records)
    return [(p["at"], (got.get(p["id"]) or {}).get("at")) for p in of(records, ticket) if p.get("at")]


def open_pause(records: list[dict], ticket: str, relayed=frozenset()) -> dict | None:
    """The ticket's newest pause that is neither answered nor ``relayed``."""
    settled = set(answers(records)) | set(relayed)
    for record in reversed(of(records, ticket)):
        if record.get("id") not in settled:
            return record
    return None


def arbiter_view(detail: dict) -> dict:
    """What the arbiter said on a pause, in the fields a lead relays. Never silent."""
    answer = detail.get("arbiter")
    if isinstance(answer, dict):
        return {"status": "answered", **{k: answer.get(k) for k in ("decision", "confidence", "option",
                                                                    "recommendation")}}
    return {"status": detail.get("arbiter_status") or "not_recorded", "reason": detail.get("arbiter_reason")}
