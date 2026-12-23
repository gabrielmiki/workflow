"""Shared by the WF-167 tests (tools/run_backfill.py): made-up notes and logs, a scratch runs dir, a bytes runner.

Not a test module (``unittest discover`` collects only ``test*.py``). The script is run as a subprocess with bytes on
stdout and stderr, so the tests see what a user sees: the exit code, the two streams and the runs dir. Every name,
session id and date here is made up.
"""

import ast
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from run_feedback_support import items, png  # noqa: F401  (re-exported for the AC tests)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "run_backfill.py"
CAPTURE = ROOT / "tools" / "run_capture.py"

SESSION = "made-up-session-0001"
DATE = "2026-02-14"
FEEDBACK = "The skill asked one question too many. \n\nSecond paragraph of the feedback."

# The header holds the session id and the run's date; a later section holds another date, which is not the run's.
# A line with a trailing space and a final blank line, so a trimmed copy differs from the input.
NOTES = (
    "# demo run notes\n"
    "\n"
    f"Run on {DATE}, a made-up pilot.\n"
    f"Session id of the original run: {SESSION}\n"
    "\n"
    "## 0. My feedback on the run\n"
    "\n"
    f"{FEEDBACK}\n"
    "\n"
    "## 1. What happened\n"
    "\n"
    "Rerun on 2026-02-20, nothing new. \n"
    "\n"
)

IDENTITY = ("repository_root", "repository_key", "skill_owner_root", "commit", "dirty", "skill_hash",
            "input_tokens", "output_tokens", "variant_branch", "variant_commit")


def capture_keys() -> set:
    """The meta.json keys ``run_capture.write_record`` builds: its ``meta = {...}`` literal, with each ``**f(...)``
    entry expanded to the keys of the dict literals ``f`` returns. Read with ``ast``, never imported."""
    tree = ast.parse(CAPTURE.read_text(encoding="utf-8"))
    funcs = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}

    def literal_keys(d: ast.Dict) -> set:
        keys = set()
        for key, value in zip(d.keys, d.values):
            if key is not None:
                keys.add(key.value)
            elif isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
                for ret in ast.walk(funcs[value.func.id]):
                    if isinstance(ret, ast.Return) and isinstance(ret.value, ast.Dict):
                        keys |= literal_keys(ret.value)
        return keys

    for node in ast.walk(funcs["write_record"]):
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict)
                and any(isinstance(t, ast.Name) and t.id == "meta" for t in node.targets)):
            return literal_keys(node.value)
    raise AssertionError("no `meta = {...}` literal in run_capture.write_record")


class Case(unittest.TestCase):
    """A scratch folder with an empty runs dir ``runs`` and an input folder ``src``."""

    #: seconds one run of the script may take (it runs the writer once per item)
    TIMEOUT = 120

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wf167-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.runs = self.tmp / "runs"
        self.runs.mkdir()
        self.src = self.tmp / "src"
        self.src.mkdir()

    def write(self, name: str, data) -> Path:
        path = self.src / name
        path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
        return path

    def notes_file(self, data: str = NOTES, name: str = "demo-run-notes.md") -> Path:
        return self.write(name, data)

    def log_file(self, data: str, name: str = "feedback-log.md") -> Path:
        return self.write(name, data)

    def backfill(self, *args, runs_dir: Path | None = None) -> subprocess.CompletedProcess:
        """Run the script with these arguments and ``--runs-dir`` (the scratch one unless given); bytes out."""
        argv = [str(a) for a in args] + ["--runs-dir", str(runs_dir or self.runs)]
        return subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True, cwd=self.tmp,
                              timeout=self.TIMEOUT)

    def run_ok(self, *args, **kw) -> list:
        """Run it, require exit 0; return the printed folders, resolved from the run's working directory."""
        done = self.backfill(*args, **kw)
        self.assertEqual(done.returncode, 0, done.stderr.decode(errors="replace"))
        return [(self.tmp / line).resolve() for line in done.stdout.decode().splitlines()]

    def tree(self, root: Path | None = None):
        """Every entry under ``root`` (dot-entries included) as ``{relative path: bytes, or "dir"}``; None if absent."""
        root = root or self.runs
        if not root.exists():
            return None
        found = {}
        for top, dirs, files in os.walk(root):
            for name in dirs:
                found[str(Path(top, name).relative_to(root))] = "dir"
            for name in files:
                path = Path(top, name)
                found[str(path.relative_to(root))] = path.read_bytes()
        return found

    def records(self) -> list:
        return sorted(p.name for p in self.runs.iterdir())

    def meta(self, folder: Path) -> dict:
        return json.loads((folder / "meta.json").read_text(encoding="utf-8"))

    def feedback(self, folder: Path) -> list:
        return items((folder / "feedback.md").read_bytes())

    def expected_meta(self, **fields) -> dict:
        return {**dict.fromkeys(IDENTITY), **fields}

    def load(self):
        """The script as a module, for its functions (``tag_for``) and faults a subprocess cannot inject."""
        if not SCRIPT.is_file():
            self.fail(f"{SCRIPT.relative_to(ROOT)} does not exist")
        spec = importlib.util.spec_from_file_location("run_backfill", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
