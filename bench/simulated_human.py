"""The simulated human of a benchmark trial (WF-99, FR-91-03, FR-91-04).

A headless cycle ends at every question to the human. ``drive`` plays the human until the run
reaches ``in_review`` or cannot go on:

1. Status ``in_review``: the trial is completed.
2. Otherwise it takes the ticket's open questions: ``human_pause`` records of the ticket with no
   later non-blank ``resolution``, oldest first. None open: the run stopped without a question.
3. It answers each one with the harness's own ``h signal resolve`` (recorded the way a human's
   answer is):
   - the first script entry in file order that has the pause's class and whose every keyword is in
     the question, case ignored. An entry for approvals answers an ``ac_approval`` too: the harness
     has a run ask in its approval, where a bare ``approve`` would be no answer (WF-105);
   - otherwise, an ``ac_approval`` gets ``approve``;
   - otherwise, the persona model, which holds the task's hidden intent, at most
     ``PERSONA_CAP`` times.
4. It resumes the run once, with one message naming every answer (never the intent).

Caps: ``PERSONA_CAP`` persona answers, then ``MAX_ROUNDS`` resumes. A cap or a failure ends the
trial as not completed, without resuming; the answers already written stay recorded.

Stdlib only, and nothing imported from the harness: the harness under test is at another ref
(NFR-91-04). It reads the container only through ``env.exec`` (Harbor's interface, in ``/app``),
the store raw (``h signal tail`` shows only the last 20 records). The agent and the persona are
the two callables it is handed: ``resume(message) -> exit code`` and
``persona(question, intent) -> answer``. ``harness_trial`` builds both on ``env.exec``.

``persona_command`` is the persona's command line: the simulated human's policy for showing the
intent to a model. It runs from ``/tmp`` with no tools and no saved session, so the agent's
``claude --continue`` in ``/app`` never picks up its conversation.
"""

from __future__ import annotations

import json
import shlex
import tomllib
from dataclasses import dataclass
from pathlib import Path

TICKET = "BENCH-1"
H = "python3 .harness/bin/h"
STORE = "work/signals/signals.jsonl"
APP = "/app"
PERSONA_CAP = 3
MAX_ROUNDS = 10
PERSONA_MODEL = "claude-haiku-5-5"
APPROVE = "approve"
PERSONA_PROMPT = (
    "You are the owner of a small software project. A developer working on a ticket asks you a "
    "question. Answer it in one short paragraph, from what you want, which is stated below. When "
    "the question offers labelled options (A, B, ...), start your answer with the label you pick. "
    "Do not ask a question back.\n\nWhat you want:\n{intent}"
)


class ScriptError(ValueError):
    """A task's ``human.toml`` that cannot be used."""


@dataclass(frozen=True)
class Entry:
    id: str
    classes: tuple[str, ...]  # the classes of question it answers (``class``: one name, or a list)
    keywords: tuple[str, ...]
    answer: str
    expected: bool = False  # the task expects this question to be asked (FR-91-09; WF-100)


@dataclass(frozen=True)
class Script:
    intent: str
    entries: tuple[Entry, ...]


def load_script(path) -> Script:
    """The task's question script. Raises ``ScriptError`` naming the file and the problem."""
    path = Path(path)
    name = path.name
    if not path.is_file():
        raise ScriptError(f"{name}: missing ({path})")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ScriptError(f"{name}: not valid TOML: {exc}") from exc
    intent = data.get("intent")
    if not isinstance(intent, str) or not intent.strip():
        raise ScriptError(f"{name}: no intent (a non-empty string)")
    raw = data.get("questions", [])
    if not isinstance(raw, list):
        raise ScriptError(f"{name}: questions must be an array of tables")
    entries, seen = [], set()
    for n, item in enumerate(raw, 1):
        where = f"{name}: entry {n}"
        if not isinstance(item, dict):
            raise ScriptError(f"{where}: not a table")
        for field in ("id", "answer"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ScriptError(f"{where}: no {field} (a non-empty string)")
        classes = item.get("class")
        classes = classes if isinstance(classes, list) else [classes]
        if not classes or not all(isinstance(c, str) and c.strip() for c in classes):
            raise ScriptError(f"{where}: no class (a non-empty string, or a non-empty list of them)")
        keywords = item.get("keywords")
        if (not isinstance(keywords, list) or not keywords
                or not all(isinstance(k, str) and k.strip() for k in keywords)):
            raise ScriptError(f"{where}: keywords must be a non-empty list of non-empty strings")
        if item["id"] in seen:
            raise ScriptError(f"{where}: duplicate id {item['id']!r}")
        seen.add(item["id"])
        expected = item.get("expected", False)
        if not isinstance(expected, bool):
            raise ScriptError(f"{where}: expected must be true or false")
        entries.append(Entry(item["id"], tuple(classes), tuple(keywords), item["answer"], expected))
    return Script(intent, tuple(entries))


def persona_command(question: str, intent: str) -> str:
    """The persona's command line; it runs outside the project (``/tmp``)."""
    argv = ["claude", "-p", "--model", PERSONA_MODEL, "--tools", "", "--no-session-persistence",
            "--system-prompt", PERSONA_PROMPT.format(intent=intent), question]
    return shlex.join(argv)


def open_pauses(records: list[dict], ticket: str = TICKET) -> list[dict]:
    """The ticket's questions with no non-blank answer yet, oldest first. A later resolution
    wins; a blank one settles nothing."""
    pauses = [r for r in records if r.get("type") == "human_pause" and r.get("ticket") == ticket]
    answered: set[str] = set()
    for rec in records:
        if rec.get("type") != "resolution":
            continue
        detail = rec.get("detail") or {}
        text = detail.get("resolution")
        if isinstance(text, str) and text.strip():
            answered.add(detail.get("ref"))
        else:
            answered.discard(detail.get("ref"))
    return [p for p in pauses if p.get("id") not in answered]


def match(pause: dict, script: Script) -> tuple[str, str | None, str | None]:
    """Who answers ``pause``: ``(by, entry id, answer)``; ``by`` ``persona`` has no answer yet."""
    detail = pause.get("detail") or {}
    cls, question = detail.get("class"), str(detail.get("question", "")).casefold()
    for entry in script.entries:
        if cls in entry.classes and all(k.casefold() in question for k in entry.keywords):
            return "script", entry.id, entry.answer
    if cls == "ac_approval":
        return "approve", None, APPROVE
    return "persona", None, None


async def _records(env) -> list[dict]:
    result = await env.exec(f"cat {STORE}", cwd=APP)
    if result.return_code != 0:
        return []
    out = []
    for line in (result.stdout or "").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


async def _status(env, ticket: str) -> str | None:
    result = await env.exec(f"{H} state show {ticket}", cwd=APP)
    try:
        state = json.loads(result.stdout or "")
    except ValueError:
        return None
    return state.get("status") if isinstance(state, dict) else None


def _message(answered: list[dict], ticket: str) -> str:
    lines = ["The human answered your questions (already recorded with h signal resolve; do not "
             "record them again):"]
    lines += [f"- {a['pause']}: {a['answer']}" for a in answered]
    lines.append(f"Continue /ticket-run {ticket} from where it stopped.")
    return "\n".join(lines)


async def drive(env, script: Script, *, persona, resume, ticket: str = TICKET) -> dict:
    """Play the human until the run reaches ``in_review`` or cannot go on; the trial's record:
    ``{completed, reason, rounds, scripted, persona, answers}``."""
    out = {"completed": False, "reason": None, "rounds": 0, "scripted": 0, "persona": 0, "answers": []}

    def end(reason: str | None) -> dict:
        out["completed"], out["reason"] = reason is None, reason
        return out

    while True:
        if await _status(env, ticket) == "in_review":
            return end(None)
        pauses = open_pauses(await _records(env), ticket)
        if not pauses:
            return end("stopped without a question")
        if out["rounds"] >= MAX_ROUNDS:
            return end("round cap")
        answered = []
        for pause in pauses:
            by, entry_id, answer = match(pause, script)
            question = str((pause.get("detail") or {}).get("question", ""))
            if by == "persona":
                if out["persona"] >= PERSONA_CAP:
                    return end("persona cap")
                try:
                    answer = await persona(question, script.intent)
                except Exception as exc:  # the model's failure ends the trial, never the benchmark
                    return end(f"persona error: {exc}")
                if not isinstance(answer, str) or not answer.strip():
                    return end("persona empty")
            result = await env.exec(f"{H} signal resolve --ref {shlex.quote(str(pause['id']))} "
                                    f"--as {shlex.quote(answer)}", cwd=APP)
            if result.return_code != 0:
                return end(f"resolve failed: exit {result.return_code}")
            if by == "persona":
                out["persona"] += 1
            elif by == "script":
                out["scripted"] += 1
            row = {"pause": pause["id"], "class": (pause.get("detail") or {}).get("class"), "by": by,
                   "entry": entry_id, "answer": answer}
            out["answers"].append(row)
            answered.append(row)
        try:
            rc = await resume(_message(answered, ticket))
        except Exception as exc:  # a timed-out or broken agent call ends the trial, not the benchmark
            return end(f"resume failed: {exc}")
        out["rounds"] += 1
        if rc != 0:
            return end(f"resume failed: exit {rc}")
