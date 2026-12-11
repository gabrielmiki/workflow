"""Fixtures shared by the WF-100 tests (bench/record.py, bench/scrub.py, the store copy).

Not a test module (``unittest discover`` collects only ``test*.py``).

- ``trial(root, **sources)``: a trial folder in Harbor 0.28.0's layout with AC-01's sources. Each
  source can be replaced (a dict is written as JSON, a str or bytes as is) or removed (``GONE``).
- ``task(root, text)``: a task folder holding ``human.toml``.
- ``rec``/``resolution``: raw signal-store records, as the store holds them (a resolution has
  ticket ``-``, as ``h signal resolve`` writes it), never folded.
- ``walk_bytes(folder)``: every regular file under ``folder``, read directly, without following
  links: the outside observation of the scrub. It never calls ``scrub``.
"""

import copy
import importlib
import itertools
import json
import os
import stat
import tempfile
from pathlib import Path

from bench_smoke_support import ROOT  # noqa: F401  (ROOT is on sys.path from here on)

GONE = object()
TICKET = "BENCH-1"
OTHER = "BENCH-2"
TASK_NAME = "taskx"
HARBOR_VERSION = "0.28.0"
MACHINE = "box"
REPEAT = 2

RESULT = {
    "schema_version": 1,
    "task_name": TASK_NAME,
    "task_checksum": "abc",
    "config": {"agent": {"name": None, "import_path": "bench.harbor_agents.harness:HarnessAgent",
                         "model_name": "m"}},
    "agent_result": {"n_input_tokens": 1000, "n_cache_tokens": 0, "n_output_tokens": 200,
                     "cost_usd": 0.5},
    "verifier_result": {"rewards": {"reward": 1.0}},
    "exception_info": None,
    "agent_execution": {"started_at": "2026-12-11T10:00:00.000000",
                        "finished_at": "2026-12-11T10:30:00.000000"},
}
HARNESS = {"ref": "HEAD", "commit": "c0ffee", "harness_tree": "t", "mode": "model",
           "preflight_exit": None, "cycle_exit": 0,
           "human": {"completed": True, "reason": None, "rounds": 1, "scripted": 1, "persona": 2,
                     "answers": [{"pause": "p1", "class": "routing", "by": "script", "entry": "q1",
                                  "answer": "A"}]}}
STDOUT_OK = "test_a ... ok\n\n----------------------------------------------------------------------\nRan 6 tests in 0.01s\n\nOK\n"
STDOUT_FAILED = ("test_a ... FAIL\n\n----------------------------------------------------------------------\n"
                 "Ran 6 tests in 0.01s\n\nFAILED (failures=1, errors=1, skipped=1)\n")
HUMAN_TOML = '''intent = "the owner's intent"

[[questions]]
id = "q1"
class = "routing"
keywords = ["follow-up"]
answer = "A"
expected = true

[[questions]]
id = "q2"
class = "technical"
keywords = ["flag"]
answer = "B"
expected = true
'''

_ids = itertools.count(1)


def stamp(minute, hour=10):
    return f"2026-12-11T{hour:02d}:{minute:02d}:00+00:00"


def rec(kind, ticket=TICKET, at=None, id=None, **detail):
    """One raw store record."""
    return {"id": id or f"r{next(_ids):010d}", "at": at or stamp(0), "type": kind, "ticket": ticket,
            "phase": "green", "detail": detail}


def resolution(ref, at, text="amended"):
    """A resolution as ``h signal resolve`` writes it: ticket ``-``."""
    return rec("resolution", ticket="-", at=at, ref=ref, resolution=text)


def full_store():
    """AC-01's store: every counted type for BENCH-1, and noise of every type for BENCH-2."""
    out = []
    for ticket, big in ((TICKET, False), (OTHER, True)):
        t = ticket
        out += [rec("gate_failure", t, check="g0"), rec("gate_failure", t, check="g2")] if not big else [rec("gate_failure", t)]
        out += [rec("ac_iteration", t, ac="AC-01") for _ in range(3 if not big else 1)]
        out += [rec("test_escape", t, ac="AC-01"), rec("compaction", t, trigger="auto"),
                rec("abort", t, reason="x"), rec("status_override", t, status="done")]
        amended = rec("scope_block", t, path="a.py", reason="out_of_scope")
        out += [amended, resolution(amended["id"], stamp(1))]
        if not big:
            out.append(rec("scope_block", t, path="b.py", reason="out_of_scope"))
        out += [rec("scope_block", t, path="AGENTS.md", reason="foundation"),
                rec("scope_block", t, path=".harness/x", reason="harness")]
        out += [rec("review_verdict", t, outcome="published", findings=2),
                rec("review_verdict", t, outcome="published", findings=3),
                rec("review_verdict", t, outcome="blocked", reason="x", findings=7)]
        p1 = rec("human_pause", t, at=stamp(0), id=f"p1{ticket}", **{"class": "routing", "question": "q?"})
        p2 = rec("human_pause", t, at=stamp(2), id=f"p2{ticket}", **{"class": "technical", "question": "r?"})
        answered_at = stamp(0, hour=11) if big else stamp(5)
        out += [p1, p2, resolution(p1["id"], answered_at, "A: yes")]
        out += [rec("context_size", t, tokens=999 if big else 100, phase="red"),
                rec("context_size", t, tokens=1999 if big else 300, phase="green")]
        out += [rec("phase", t, at=stamp(0), **{"from": "plan", "to": "red"}),
                rec("phase", t, at=stamp(3), **{"from": "red", "to": "green"}),
                rec("phase", t, at=stamp(10), **{"from": "green", "to": "g2"})]
        if big:
            out += [rec("phase", t, at=stamp(40), **{"from": "g2", "to": "close"})]
    return out


def store_text(records):
    return "".join(json.dumps(r) + "\n" for r in records)


def _put(path, value):
    if value is GONE:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, bytes):
        path.write_bytes(value)
    elif isinstance(value, str):
        path.write_text(value)
    else:
        path.write_text(json.dumps(value, indent=2))


def trial(root, *, name="trial", result=None, harness=None, store=None, stdout=None):
    """A trial folder; ``None`` means AC-01's source, ``GONE`` removes it."""
    folder = Path(root) / name
    folder.mkdir(parents=True)
    _put(folder / "result.json", copy.deepcopy(RESULT) if result is None else result)
    _put(folder / "agent" / "harness.json", copy.deepcopy(HARNESS) if harness is None else harness)
    _put(folder / "agent" / "signals.jsonl", store_text(full_store()) if store is None else store)
    _put(folder / "verifier" / "test-stdout.txt", STDOUT_OK if stdout is None else stdout)
    return folder


def task(root, text=HUMAN_TOML, name=TASK_NAME):
    folder = Path(root) / name
    folder.mkdir(parents=True)
    if text is not GONE:
        (folder / "human.toml").write_text(text)
    return folder


def tmpdir(case, prefix="wf100-"):
    d = tempfile.TemporaryDirectory(prefix=prefix)
    case.addCleanup(d.cleanup)
    return Path(d.name)


def module(case, name):
    """``bench.<name>``, or a test failure (not an import error) while it does not exist."""
    try:
        return importlib.import_module(f"bench.{name}")
    except ImportError as e:
        case.fail(f"bench.{name} is not importable: {e}")


def build(case, trial_dir, task_dir, **kw):
    mod = module(case, "record")
    args = {"repeat": REPEAT, "harbor_version": HARBOR_VERSION, "machine": MACHINE, **kw}
    return mod.build(Path(trial_dir), task_dir=Path(task_dir), **args)


def write(case, results, trials, environ):
    mod = module(case, "record")
    return mod.write(Path(results), trials, harbor_version=HARBOR_VERSION, machine=MACHINE,
                     environ=environ)


#: AC-01's measures, computed by hand from the fixture above (the OK row).
EXPECTED = {
    "pass": True, "tests_passed": 1.0, "completed": True, "cost_usd": 0.5, "tokens": 1200,
    "minutes": 30.0, "scripted": 1, "persona": 2, "expected_missed": 1,
    "gate_failures": 2, "ac_iterations": 3, "test_escapes": 1, "compactions": 1, "aborts": 1,
    "status_overrides": 1, "scope_blocks_amended": 1, "scope_blocks_drift": 1, "guard_refusals": 2,
    "review_findings": 5, "human_pauses": 2, "pause_minutes": 5.0, "context_tokens_max": 300,
    "minutes_normalize": None, "minutes_plan": None, "minutes_red": 3.0, "minutes_green": 7.0,
    "minutes_g1": None, "minutes_g2": None, "minutes_close": None, "minutes_pr-review": None,
}
PHASE_KEYS = [k for k in EXPECTED if k.startswith("minutes_")]
SIGNAL_MEASURES = ["gate_failures", "ac_iterations", "test_escapes", "compactions", "aborts",
                   "status_overrides", "scope_blocks_amended", "scope_blocks_drift",
                   "guard_refusals", "review_findings", "human_pauses", "pause_minutes",
                   "context_tokens_max", *PHASE_KEYS]


def assert_missing(case, record, names):
    """Each name is ``None`` in measures with a non-empty reason in missing; never 0."""
    for n in names:
        case.assertIn(n, record["measures"], f"{n} is not a key of measures")
        case.assertIsNone(record["measures"][n], f"{n} should be missing, got {record['measures'][n]!r}")
        case.assertTrue(str(record["missing"].get(n) or "").strip(), f"{n} has no reason in missing")


def walk_bytes(folder):
    """``({relative path: bytes} of regular files, [relative paths of links])``, never following a link."""
    files, links = {}, []
    def _raise(exc):
        raise exc

    for top, dirs, names in os.walk(folder, followlinks=False, onerror=_raise):
        for n in dirs + names:
            p = Path(top) / n
            mode = os.lstat(p).st_mode
            rel = p.relative_to(folder).as_posix()
            if stat.S_ISLNK(mode):
                links.append(rel)
            elif stat.S_ISREG(mode):
                files[rel] = p.read_bytes()
    return files, links


def holding(folder, value):
    """The regular files under ``folder`` whose bytes contain ``value``."""
    needle = value.encode() if isinstance(value, str) else value
    files, _ = walk_bytes(folder)
    return sorted(rel for rel, data in files.items() if needle in data)
