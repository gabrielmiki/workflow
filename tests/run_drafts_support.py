"""Shared by the WF-166 tests (tools/run_drafts.py): scratch run records with real feedback, a bytes-I/O runner.

Not a test module (``unittest discover`` collects only ``test*.py``). Records are built by the real producers: ``run.md``
by ``run_capture.render_run`` (loaded from ``tools/run_capture.py``), items by running ``tools/run_feedback.py``. So the
tests read what those scripts really write, and a change to either format shows here. ``run_drafts.py`` runs as a
subprocess, from inside the scratch folder, so the tests see what a user sees: the exit code, both streams, the files.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "run_drafts.py"
FEEDBACK = ROOT / "tools" / "run_feedback.py"
CAPTURE = ROOT / "tools" / "run_capture.py"


def load_capture():
    spec = importlib.util.spec_from_file_location("run_capture", CAPTURE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RUN_CAPTURE = load_capture()


def said(text: str) -> dict:
    """A transcript line of a message the author typed."""
    return {"type": "user", "sessionId": "s-1", "timestamp": "2026-03-04T23:31:00Z",
            "message": {"role": "user", "content": text}}


def wrote(path: str) -> dict:
    """A transcript line of one Write tool call."""
    block = {"type": "tool_use", "id": "w", "name": "Write", "input": {"file_path": path, "content": "x"}}
    return {"type": "assistant", "sessionId": "s-1", "timestamp": "2026-03-04T23:33:00Z",
            "message": {"role": "assistant", "content": [block, {"type": "text", "text": "ok"}]}}


class Case(unittest.TestCase):
    """A scratch folder holding a runs dir and an empty evals dir, both made here."""

    #: seconds one run of a script may take; the scripts wait for a run's lock without a timeout
    TIMEOUT = 120

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wf166-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.runs = self.tmp / "runs"
        self.runs.mkdir()
        self.project = self.tmp / "proj"
        self.evals = self.tmp / "evals"
        self.evals.mkdir()

    def make_record(self, name: str, skill: str, messages=("Start the run.",), writes=()) -> Path:
        """A run record as run_capture.py writes one: ``meta.json`` and a ``run.md`` from ``render_run``."""
        folder = self.runs / name
        folder.mkdir()
        lines = [said(m) for m in messages] + [wrote(str(self.project / p)) for p in writes]
        (folder / "run.md").write_text(RUN_CAPTURE.render_run(lines, skill, self.project), encoding="utf-8")
        (folder / "meta.json").write_text(json.dumps({"skill": skill, "session_id": f"s-{name}"}))
        return folder

    def add_item(self, run: str, tag: str, text: str) -> str:
        """Save one item with the real run_feedback.py; returns its id."""
        done = subprocess.run([sys.executable, str(FEEDBACK), "--tag", tag, "--run", run, "--runs-dir",
                               str(self.runs), "--json", "--", text], capture_output=True, timeout=self.TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode(errors="replace"))
        return json.loads(done.stdout)["item_id"]

    def drafts(self, *argv: str) -> subprocess.CompletedProcess:
        """Run run_drafts.py with these arguments from inside the scratch folder; stdout and stderr are bytes."""
        return subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True, cwd=self.tmp,
                              timeout=self.TIMEOUT)

    def list_skill(self, skill: str = "architecture") -> subprocess.CompletedProcess:
        return self.drafts("list", "--skill", skill, "--runs-dir", str(self.runs))

    def make(self, run: str, item: str, evals: Path | None = None, skill: str = "architecture"):
        return self.drafts("make", "--skill", skill, "--run", run, "--item", item,
                           "--evals-dir", str(evals or self.evals), "--runs-dir", str(self.runs))

    def make_failing_at(self, folder: str, run: str, item: str) -> subprocess.CompletedProcess:
        """``make`` in a subprocess whose ``Path.mkdir`` of a folder named ``folder`` fails with an OSError: a disk
        that fails part-way through the case files, after the claim and the ``used.json`` mark."""
        inject = ("import errno, sys\nfrom pathlib import Path\nreal = Path.mkdir\n"
                  "def mkdir(self, *a, **k):\n"
                  f"    if self.name == {folder!r}:\n"
                  "        raise OSError(errno.ENOSPC, 'injected', str(self))\n"
                  "    return real(self, *a, **k)\n"
                  "Path.mkdir = mkdir\n"
                  f"sys.path.insert(0, {str(SCRIPT.parent)!r})\nimport run_drafts\n"
                  "sys.exit(run_drafts.main(sys.argv[1:]))\n")
        return subprocess.run([sys.executable, "-c", inject, "make", "--skill", "architecture", "--run", run,
                               "--item", item, "--evals-dir", str(self.evals), "--runs-dir", str(self.runs)],
                              capture_output=True, cwd=self.tmp, timeout=self.TIMEOUT)

    def listed(self, done: subprocess.CompletedProcess) -> list:
        """The lines of a successful ``list``, each split into (run, id, first line)."""
        self.assertEqual(done.returncode, 0, done.stderr.decode(errors="replace"))
        self.assertEqual(done.stderr, b"")
        return [tuple(line.split("\t", 2)) for line in done.stdout.decode().splitlines()]

    def tree(self, top: Path | None = None) -> dict:
        """Every path under ``top`` (the scratch folder by default), relative, mapped to its bytes (None for a folder)."""
        top = top or self.tmp
        return {p.relative_to(top).as_posix(): (None if p.is_dir() else p.read_bytes())
                for p in sorted(top.rglob("*"))}
