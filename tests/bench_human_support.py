"""Fixtures shared by the WF-99 tests (bench/simulated_human.py and its wiring in harness_trial).

Not a test module (``unittest discover`` collects only ``test*.py``).

The simulated human is driven against a real install of the harness at HEAD: its ``h`` commands
really run and the signal store is real. Faked, as external boundaries:

- the agent: ``FakeAgent`` is the ``resume`` callable; each resume runs the next of its steps
  (append a pause through ``h signal emit``, or write the ticket state);
- the persona model: ``FakePersona``.

``LocalEnv`` stands in for Harbor's environment: ``exec`` runs ``bash -c`` in the scratch repo
(``/app``) or a temporary folder (``/tmp``). Its ``fail`` substrings answer exit 1 without running
the command; the one use is AC-07's "resolve fails", since the real ``h signal resolve`` cannot
fail for a valid open pause with a non-blank answer.
"""

import asyncio
import atexit
import importlib
import json
import shutil
import subprocess
import sys
import tempfile
import textwrap
import types
import unittest
from pathlib import Path

from bench_harness_support import h, scratch_install  # noqa: F401  (also puts ROOT on sys.path)

TICKET = "BENCH-1"
STORE = "work/signals/signals.jsonl"
INTENT = "The owner wants --top N; zero and words are refused with exit 2. SECRET-INTENT-7f3a"
HOSTILE = 'a "b" $(touch x) `y`\nz'

_CACHE = {}


class _Keep(unittest.TestCase):
    """A TestCase whose cleanups run at exit: the one cached install outlives the first test."""

    def runTest(self):  # pragma: no cover  (never run; lets the case be built by hand)
        pass

    def addCleanup(self, fn, *args, **kwargs):
        atexit.register(fn, *args, **kwargs)


def human_mod(case):
    """``bench.simulated_human``, or a test failure (not an import error) while it does not exist."""
    try:
        return importlib.import_module("bench.simulated_human")
    except ImportError as e:
        case.fail(f"bench.simulated_human is not importable: {e}")


def fresh_repo(case):
    """A copy of one scratch install of the harness at HEAD, private to the test."""
    if "repo" not in _CACHE:
        _CACHE["repo"] = scratch_install(_Keep())
    tmp = Path(tempfile.mkdtemp(prefix="wf99-repo-"))
    case.addCleanup(shutil.rmtree, tmp, True)
    repo = tmp / "repo"
    shutil.copytree(_CACHE["repo"], repo, symlinks=True)
    return repo


class LocalEnv:
    """Harbor's ``exec`` against the scratch repo. ``calls``: ``(command, cwd, env)``."""

    def __init__(self, repo, fail=()):
        self.repo = Path(repo)
        self.tmp = Path(tempfile.mkdtemp(prefix="wf99-tmp-"))
        atexit.register(shutil.rmtree, self.tmp, True)
        self.fail = list(fail)
        self.calls = []

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        self.calls.append((command, cwd, dict(env or {})))
        if any(sub in command for sub in self.fail):
            return types.SimpleNamespace(return_code=1, stdout="", stderr="injected failure")
        where = {"/app": self.repo, "/tmp": self.tmp, None: self.repo}[cwd]
        p = subprocess.run(["bash", "-c", command], cwd=where, capture_output=True, text=True,
                           timeout=300)
        return types.SimpleNamespace(return_code=p.returncode, stdout=p.stdout, stderr=p.stderr)


def pause(repo, cls, question, ticket=TICKET):
    """Append an open ``human_pause`` with the harness's own ``h signal emit``; its id."""
    p = h(repo, "signal", "emit", "--type", "human_pause", "--ticket", ticket, "--phase", "normalize",
          "--kv", f"class={cls}", "--kv", f"question={question}")
    if p.returncode != 0:
        raise AssertionError(f"h signal emit failed: {p.stderr}")
    return p.stdout.strip()


def noise(repo, n, ticket="BENCH-2"):
    """``n`` records of another ticket (``checkpoint`` signals), appended after whatever is there."""
    for i in range(n):
        p = h(repo, "signal", "emit", "--type", "checkpoint", "--ticket", ticket, "--kv", "name=C1")
        if p.returncode != 0:
            raise AssertionError(f"h signal emit failed: {p.stderr}")


def set_status(repo, status):
    """The ticket's state file, as the agent's harness would leave it."""
    folder = Path(repo) / ".harness" / "run" / "state"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{TICKET}.json").write_text(json.dumps({"ticket": TICKET, "status": status}))


def store(repo):
    """Every record of the repo's signal store, in file order."""
    path = Path(repo) / STORE
    if not path.is_file():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue  # a line a test made unreadable on purpose (AC-08)
        if isinstance(rec, dict):
            out.append(rec)
    return out


def resolutions(repo, ref=None):
    """The ``resolution`` records, in store order (only those of ``ref`` when given)."""
    out = [r for r in store(repo) if r["type"] == "resolution"]
    return [r for r in out if ref is None or r["detail"]["ref"] == ref]


def write_script(case, text):
    """A ``human.toml`` holding ``text`` (dedented) in a temporary folder; its path."""
    tmp = Path(tempfile.mkdtemp(prefix="wf99-script-"))
    case.addCleanup(shutil.rmtree, tmp, True)
    path = tmp / "human.toml"
    path.write_text(textwrap.dedent(text))
    return path


def entry(id_, cls, keywords, answer):
    kws = ", ".join(json.dumps(k) for k in keywords)
    return f'[[questions]]\nid = {json.dumps(id_)}\nclass = {json.dumps(cls)}\nkeywords = [{kws}]\nanswer = {json.dumps(answer)}\n'


def script(case, *entries, intent=INTENT):
    """``load_script`` of a ``human.toml`` with ``intent`` and ``entries`` (``entry(...)`` texts)."""
    text = f"intent = {json.dumps(intent)}\n\n" + "\n".join(entries)
    return human_mod(case).load_script(write_script(case, text))


class FakeAgent:
    """The ``resume`` callable. Each call records its message, then runs ``steps[i]`` (a function
    of the repo) if there is one; returns ``rc``."""

    def __init__(self, repo, steps=(), rc=0, then=None):
        self.repo = repo
        self.steps = list(steps)
        self.then = then  # run after the listed steps are used up, on every further resume
        self.rc = rc
        self.messages = []

    async def __call__(self, message):
        self.messages.append(message)
        i = len(self.messages) - 1
        step = self.steps[i] if i < len(self.steps) else self.then
        if step is not None:
            step(self.repo)
        return self.rc


class FakePersona:
    """The ``persona`` callable: records ``(question, intent)``; answers from ``answers`` in turn
    (the last one repeats), or raises ``error``."""

    def __init__(self, answers=("blue",), error=None):
        self.answers = list(answers)
        self.error = error
        self.calls = []

    async def __call__(self, question, intent):
        self.calls.append((question, intent))
        if self.error is not None:
            raise self.error
        return self.answers[min(len(self.calls), len(self.answers)) - 1]


def drive(case, env, script_, persona, agent):
    """``simulated_human.drive`` run to its end; its result."""
    mod = human_mod(case)
    return asyncio.run(mod.drive(env, script_, persona=persona, resume=agent))
