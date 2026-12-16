"""One trial in, one record out; a run's records written and its results scrubbed (#91, WF-100).

FR-91-08, FR-91-09, NFR-91-02. A record is the format ``bench/compare.py`` reads, one JSON object
per line: ``{"task", "repeat", "fingerprint": {"model", "harness_tree", "task_hash",
"harbor_version", "machine"}, "measures": {…}}``, plus three keys compare ignores: ``missing``
(measure → why it could not be read), ``store`` (the signal store's readable and unreadable line
counts, or ``null`` without a store), ``error`` (Harbor's exception message), ``capped`` (``cost``
or ``time`` when the benchmark stopped the trial there, WF-102; such a trial neither passed nor
completed, whatever its hidden tests say) and ``early_stop`` (true when the harness ended the trial by
itself with no round and no question, WF-155: a result of the harness, shown apart; its ``pass``,
``completed`` and ``expected_missed`` are missing, ``stopped early``, and what it spent and its
tests keep their values).

A measure that cannot be read is ``null`` with a reason, never ``0``: every name of ``MEASURES``
is always a key. ``build`` never raises on a trial's content.

The trial folder is Harbor 0.28.0's: ``result.json``, ``agent/harness.json`` (WF-98, with
``human`` from WF-99), ``agent/signals.jsonl`` (the store, copied out of the container) and
``verifier/test-stdout.txt``. The store is read raw, as the harness at the trial's ref wrote it;
nothing here imports the harness.
"""

from __future__ import annotations

import errno
import json
import math
import os
import re
import stat
import tempfile
from datetime import datetime
from pathlib import Path

from bench import scrub as scrub_mod
from bench import simulated_human

TICKET = simulated_human.TICKET
PHASES = ("normalize", "plan", "red", "green", "g1", "g2", "close", "pr-review")
COUNTS = {  # measure: the store record type it counts
    "gate_failures": "gate_failure",
    "ac_iterations": "ac_iteration",
    "test_escapes": "test_escape",
    "human_pauses": "human_pause",
    "compactions": "compaction",
    "aborts": "abort",
    "status_overrides": "status_override",
}
GUARD_TIERS = ("foundation", "harness")
SIGNAL_MEASURES = (*COUNTS, "scope_blocks_amended", "scope_blocks_drift", "guard_refusals",
                   "review_findings", "pause_minutes", "context_tokens_max",
                   *(f"minutes_{p}" for p in PHASES))
HUMAN_MEASURES = ("completed", "scripted", "persona", "expected_missed")
MEASURES = ("pass", "tests_passed", "cost_usd", "tokens", "minutes", *HUMAN_MEASURES,
            *SIGNAL_MEASURES)
RECORDS = "records.jsonl"
# harness.json's ``capped`` (WF-102): the trial writes these words, this module checks them.
BY_COST, BY_TIME = "cost", "time"
STOPPED = "stopped at its cap"  # human.reason of a capped trial
EARLY_STOP = "stopped without a question"  # human.reason of a trial that ended with none: simulated_human.drive's literal (WF-155)
EARLY_MISSING = "stopped early"
EARLY_MEASURES = ("pass", "completed", "expected_missed")
# Why a trial is an error, not a result (FR-91-16): fixed sentences, so that nothing Harbor or the
# agent wrote reaches the report. The last three are the trial's to find (harness.json's ``error``).
NO_RESULT = "no result from Harbor"
NOT_RUN = "the trial could not run"
PREFLIGHT_FAILED = "the preflight failed"
NOT_STARTED = "the cycle did not start"
PROVIDER_FAILED = "the provider failed"
ERRORS = frozenset({NO_RESULT, NOT_RUN, PREFLIGHT_FAILED, NOT_STARTED, PROVIDER_FAILED})
# Harbor's exceptions that are the trial's own doing: it ran out of time, or its code hung the tests.
RESULT_EXCEPTIONS = frozenset({"AgentTimeoutError", "VerifierTimeoutError"})
MAX_READ = 64 * 1024 * 1024  # a trial file larger than this is not read


class _Measures:
    """``measures`` and ``missing``, filled so a name is either a value or a reason."""

    def __init__(self):
        self.values = {name: None for name in MEASURES}
        self.missing: dict[str, str] = {}

    def set(self, name, value, reason=""):
        self.values[name] = value
        if value is None:
            self.missing[name] = reason or "not recorded"
        else:
            self.missing.pop(name, None)

    def lack(self, names, reason):
        for name in names:
            self.set(name, None, reason)


def _get(data, *keys):
    for key in keys:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _number(value) -> bool:
    """A finite int or float, not a bool: compare refuses anything else (review F-04)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _read(path: Path):
    """``(text, None)`` or ``(None, reason)``. The trial's folders are bind-mounted into the
    container, so a file there may be a link the agent planted: it is opened without following
    links or blocking, must be a regular file, and is read up to ``MAX_READ`` bytes."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None, f"no {path.name}"
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENXIO):  # a link (O_NOFOLLOW), or a socket
            return None, f"{path.name} is not a regular file"
        return None, f"{path.name} cannot be read: {exc.strerror}"
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            return None, f"{path.name} is not a regular file"
        if st.st_size > MAX_READ:
            return None, f"{path.name} is larger than {MAX_READ} bytes"
        return f.read(MAX_READ).decode("utf-8", errors="replace"), None


def _json(path: Path):
    """``(object, None)`` or ``(None, reason)``."""
    text, why = _read(path)
    if text is None:
        return None, why
    try:
        value = json.loads(text)
    except (ValueError, RecursionError) as exc:  # JSONDecodeError, and a number or nesting too large
        return None, f"{path.name} is not JSON: {type(exc).__name__}"
    if not isinstance(value, dict):
        return None, f"{path.name} is not a JSON object"
    return value, None


def _minutes(start, end) -> float | None:
    try:
        spent = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    except (TypeError, ValueError):
        return None
    return round(spent.total_seconds() / 60, 4)


# ── Harbor: result.json and the verifier's output ──────────────────────────────────────────


def _harbor(trial: Path, m: _Measures, fingerprint: dict) -> str | None:
    """Fills pass, cost, tokens, minutes and the fingerprint's model and task hash; returns
    Harbor's exception message."""
    result, why = _json(trial / "result.json")
    if result is None:
        m.lack(("pass", "cost_usd", "tokens", "minutes"), f"Harbor's {why}")
        return None
    fingerprint["model"] = _get(result, "config", "agent", "model_name")
    fingerprint["task_hash"] = _get(result, "task_checksum")
    reward = _get(result, "verifier_result", "rewards", "reward")
    m.set("pass", reward == 1 if _number(reward) else None, "Harbor recorded no verifier reward")
    cost = _get(result, "agent_result", "cost_usd")
    m.set("cost_usd", cost if _number(cost) else None, "Harbor recorded no agent_result.cost_usd")
    n_in = _get(result, "agent_result", "n_input_tokens")
    n_out = _get(result, "agent_result", "n_output_tokens")
    m.set("tokens", n_in + n_out if _number(n_in) and _number(n_out) else None,
          "Harbor recorded no agent_result input and output token counts")
    m.set("minutes", _minutes(_get(result, "agent_execution", "started_at"),
                              _get(result, "agent_execution", "finished_at")),
          "Harbor recorded no agent_execution start and finish")
    message = _get(result, "exception_info", "exception_message")
    return message if isinstance(message, str) else None


_RAN = re.compile(r"^Ran (\d+) tests? in ", re.M)
_COUNT = re.compile(r"(?:^|, )(failures|errors|skipped)=(\d+)")  # not "expected failures="
_OUTCOME = re.compile(r"^(OK|FAILED)(?: \(([^)]*)\))?\s*$", re.M)


def test_output(trial_dir):
    """What the trial's hidden tests printed: ``(text, None)``, or ``(None, reason)``."""
    return _read(Path(trial_dir) / "verifier" / "test-stdout.txt")


def _tests_passed(trial: Path, m: _Measures) -> None:
    text, why = test_output(trial)
    if text is None:
        return m.set("tests_passed", None, f"verifier/{why}")
    ran = _RAN.findall(text)
    outcome = _OUTCOME.findall(text)
    if not ran or not outcome:
        return m.set("tests_passed", None, "the verifier's output has no unittest summary")
    try:  # a count past Python's integer-string limit raises ValueError (review F-05)
        total = int(ran[-1])
        counts = dict(_COUNT.findall(outcome[-1][1] or ""))
        lost = sum(int(counts.get(k, 0)) for k in ("failures", "errors", "skipped"))
    except ValueError:
        return m.set("tests_passed", None, "the verifier's summary holds a count too large to read")
    if total == 0:
        return m.set("tests_passed", None, "the verifier ran 0 tests")
    m.set("tests_passed", (total - lost) / total)


# ── the simulated human: harness.json and the task's question script ─────────────────────


def _human(trial: Path, task_dir: Path, m: _Measures, fingerprint: dict) -> None:
    harness, why = _json(trial / "agent" / "harness.json")
    if harness is None:
        return m.lack(HUMAN_MEASURES, f"agent/{why}")
    tree = harness.get("harness_tree")
    fingerprint["harness_tree"] = tree if isinstance(tree, str) else None
    human = harness.get("human")
    if not isinstance(human, dict):
        return m.lack(HUMAN_MEASURES, "harness.json has no human (a no-model trial)")
    completed = human.get("completed")
    m.set("completed", completed if isinstance(completed, bool) else None, "human.completed is not recorded")
    for name in ("scripted", "persona"):
        value = human.get(name)
        m.set(name, value if _number(value) else None, f"human.{name} is not recorded")
    try:
        script = simulated_human.load_script(Path(task_dir) / "human.toml")
    except simulated_human.ScriptError as exc:
        return m.set("expected_missed", None, f"the task's question script: {exc}")
    except OSError as exc:  # it exists but cannot be read (review F-03)
        return m.set("expected_missed", None, f"the task's question script cannot be read: {exc.strerror}")
    answers = human.get("answers")
    if not isinstance(answers, list):
        return m.set("expected_missed", None, "human.answers is not recorded")
    asked = {row["entry"] for row in answers if isinstance(row, dict) and isinstance(row.get("entry"), str)}
    m.set("expected_missed", sum(1 for e in script.entries if e.expected and e.id not in asked))


def failure(trial_dir) -> str | None:
    """Why the trial is an error (one of ``ERRORS``), or None when it is a result. In order: no
    readable result.json; Harbor's exception; what the trial itself found. The agent can write
    harness.json: an ``error`` that is none of the sentences is an error, and is never repeated."""
    result, _ = _json(Path(trial_dir) / "result.json") if trial_dir else (None, None)
    if result is None:
        return NO_RESULT
    raised = result.get("exception_info")
    if raised:
        kind = _get(raised, "exception_type")
        return None if isinstance(kind, str) and kind in RESULT_EXCEPTIONS else NOT_RUN
    harness, _ = _json(Path(trial_dir) / "agent" / "harness.json")
    error = _get(harness, "error")
    if error is None:
        return None
    return error if isinstance(error, str) and error in ERRORS else NOT_RUN


def cost(trial_dir) -> float | None:
    """What an attempt spent, in USD: its reported cost, 0 when its agent never started, or None
    when it is not known (no folder, no readable result.json, or no cost reported)."""
    result, _ = _json(Path(trial_dir) / "result.json") if trial_dir else (None, None)
    if result is None:
        return None
    value = _get(result, "agent_result", "cost_usd")
    if _number(value) and value >= 0:
        return value
    return None if _get(result, "agent_execution", "started_at") else 0.0


def capped(trial_dir) -> str | None:
    """``cost`` or ``time`` when harness.json says the trial was stopped there, else None. The agent
    can write that file: any other value is no cap, and is never repeated."""
    harness, _ = _json(Path(trial_dir) / "agent" / "harness.json")
    by = _get(harness, "capped", "by")
    return by if isinstance(by, str) and by in (BY_COST, BY_TIME) else None


def early_stop(trial_dir) -> bool:
    """Whether the harness ended the trial by itself before any question (WF-155): the exact record
    of ``simulated_human.drive`` (reason ``EARLY_STOP``, the integer 0 rounds, ``completed`` false),
    no cap, no error, and no exception of Harbor's. The agent can write harness.json: anything
    else is not an early stop."""
    trial = Path(trial_dir)
    harness, _ = _json(trial / "agent" / "harness.json")
    human = _get(harness, "human")
    if not isinstance(human, dict) or harness.get("capped") is not None or harness.get("error") is not None:
        return False
    rounds = human.get("rounds")
    if human.get("reason") != EARLY_STOP or type(rounds) is not int or rounds != 0 \
            or human.get("completed") is not False:
        return False
    result, _ = _json(trial / "result.json")
    return result is not None and not result.get("exception_info")


# ── the signal store ───────────────────────────────────────────────────────────────────────


def _readable(record) -> bool:
    if not isinstance(record, dict):
        return False
    if not isinstance(record.get("type"), str) or not isinstance(record.get("ticket"), str):
        return False
    if record["type"] == "human_pause" and not isinstance(record.get("id"), str):
        return False
    if record["type"] == "resolution" and not isinstance(_get(record, "detail", "ref"), str):
        return False
    return True


def _store(trial: Path):
    """``(records, counts, None)``, or ``(None, counts, reason)`` when the store cannot be read."""
    text, why = _read(trial / "agent" / "signals.jsonl")
    if text is None:
        return None, None, f"no readable signal store: agent/{why}"
    records, unreadable = [], 0
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except (ValueError, RecursionError):
            record = None
        if _readable(record):
            records.append(record)
        else:
            unreadable += 1
    counts = {"records": len(records), "unreadable": unreadable}
    if not records and unreadable:
        return None, counts, f"the signal store is unreadable: {unreadable} unreadable lines, none readable"
    return records, counts, None


def _answers(records: list[dict]) -> dict[str, dict]:
    """The last resolution of each referenced record; a blank one reopens it. A resolution is
    written with ticket ``-``, so it is joined by ``detail.ref`` whatever its ticket."""
    out: dict[str, dict] = {}
    for r in records:
        if r["type"] != "resolution":
            continue
        ref, text = r["detail"]["ref"], _get(r, "detail", "resolution")
        if isinstance(text, str) and text.strip():
            out[ref] = r
        else:
            out.pop(ref, None)
    return out


def _signals(records: list[dict], m: _Measures) -> None:
    mine = [r for r in records if r["ticket"] == TICKET]
    answers = _answers(records)
    for name, kind in COUNTS.items():
        m.set(name, sum(1 for r in mine if r["type"] == kind))

    blocks = [r for r in mine if r["type"] == "scope_block"]
    out_of_scope = [r for r in blocks if _get(r, "detail", "reason") == "out_of_scope"]
    amended = [r for r in out_of_scope if isinstance(r.get("id"), str)
               and _get(answers.get(r["id"]), "detail", "resolution") == "amended"]
    m.set("scope_blocks_amended", len(amended))
    m.set("scope_blocks_drift", len(out_of_scope) - len(amended))
    m.set("guard_refusals", sum(1 for r in blocks if _get(r, "detail", "reason") in GUARD_TIERS))

    m.set("review_findings", sum(
        _get(r, "detail", "findings") for r in mine
        if r["type"] == "review_verdict" and _get(r, "detail", "outcome") == "published"
        and _number(_get(r, "detail", "findings"))))

    waited = 0.0
    for r in mine:
        if r["type"] == "human_pause" and r["id"] in answers:  # a pause's id is a string (_readable)
            spent = _minutes(r.get("at"), answers[r["id"]].get("at"))
            waited += spent or 0.0
    m.set("pause_minutes", waited)

    tokens = [_get(r, "detail", "tokens") for r in mine if r["type"] == "context_size"]
    tokens = [t for t in tokens if _number(t)]
    m.set("context_tokens_max", max(tokens) if tokens else None, "no context_size record")

    phases = [r for r in mine if r["type"] == "phase"]
    spent: dict[str, float] = {}
    for cur, nxt in zip(phases, phases[1:]):
        name = _get(cur, "detail", "to")
        minutes = _minutes(cur.get("at"), nxt.get("at"))
        if name in PHASES and minutes is not None:
            spent[name] = spent.get(name, 0.0) + minutes
    for name in PHASES:
        m.set(f"minutes_{name}", spent.get(name), f"phase {name} never ended")


# ── the seams ──────────────────────────────────────────────────────────────────────────────


def build(trial_dir, *, task_dir, repeat, harbor_version, machine) -> dict:
    """One trial's record. Never raises on the trial's content: what cannot be read is missing."""
    trial, task_dir = Path(trial_dir), Path(task_dir)
    m = _Measures()
    fingerprint = {"model": None, "harness_tree": None, "task_hash": None,
                   "harbor_version": harbor_version, "machine": machine}
    error = _harbor(trial, m, fingerprint)
    _tests_passed(trial, m)
    _human(trial, task_dir, m, fingerprint)
    by = capped(trial)
    if by is not None:
        m.set("pass", False)
        m.set("completed", False)
    early = by is None and early_stop(trial)
    if early:
        m.lack(EARLY_MEASURES, EARLY_MISSING)
    records, counts, why = _store(trial)
    if records is None:
        m.lack(SIGNAL_MEASURES, why)
    else:
        _signals(records, m)
    return {"task": task_dir.name, "repeat": repeat, "fingerprint": fingerprint,
            "measures": m.values, "missing": m.missing, "store": counts, "error": error,
            "capped": by, "early_stop": early}


def write(results_dir, trials, *, harbor_version, machine, environ) -> Path:
    """Writes ``<results_dir>/records.jsonl`` (one record per ``(trial_dir, task_dir, repeat)``,
    in order), then scrubs every file under ``results_dir`` of the credentials in ``environ``
    and of the known token formats. Returns the records file."""
    secrets = scrub_mod.secrets(environ)  # a value that cannot be scrubbed refuses the write first
    results = Path(results_dir)
    results.mkdir(parents=True, exist_ok=True)
    path = results / RECORDS
    try:
        lines = [json.dumps(build(trial, task_dir=task, repeat=repeat, harbor_version=harbor_version,
                                  machine=machine)) + "\n" for trial, task, repeat in trials]
        # Redacted before it is written: a scrub that fails later leaves no clear record behind.
        # A new file renamed over the name: a link or hard link already there is replaced, never
        # written through (review F-01).
        fd, tmp = tempfile.mkstemp(dir=results, prefix=".records-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(scrub_mod.redact("".join(lines).encode(), secrets))
                os.fchmod(f.fileno(), 0o644)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    finally:
        scrub_mod.scrub(results, secrets)  # whatever happened above, nothing under results keeps a secret
    return path
