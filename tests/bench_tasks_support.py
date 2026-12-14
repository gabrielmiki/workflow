"""Fixtures shared by the WF-104 and WF-105 tests (the tasks of ``bench/tasks``, smoke's listing checks).

Not a test module (``unittest discover`` collects only ``test*.py``). A task's hidden tests run here
without Docker: the starting project is copied to a temporary folder, and ``solve.sh`` and the hidden
tests run with ``/app`` replaced by it. Nothing runs inside ``bench/tasks``.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from bench_smoke_support import ROOT, require_docker, smoke

TASKS = ROOT / "bench" / "tasks"
BUG, SCOPE, PLAIN = "bug-fix", "scope-temptation", "plain-feature"
READINGS, RUNTIME = "two-readings", "runtime-app"

# Runs the module named by argv[1] and prints {test method: passed}; a failed subtest fails its test.
_RUNNER = """
import io, json, sys, unittest
sys.path.insert(0, ".")
class Result(unittest.TextTestResult):
    def __init__(self, *a, **k):
        super().__init__(*a, **k); self.seen = {}
    def startTest(self, test):
        super().startTest(test); self.seen[test._testMethodName] = True
    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err: self.seen[test._testMethodName] = False
    def addFailure(self, test, err):
        super().addFailure(test, err); self.seen[test._testMethodName] = False
    def addError(self, test, err):
        super().addError(test, err); self.seen[getattr(test, "_testMethodName", str(test))] = False
suite = unittest.defaultTestLoader.loadTestsFromName(sys.argv[1])
print(json.dumps(unittest.TextTestRunner(stream=io.StringIO(), resultclass=Result).run(suite).seen))
"""


def temp(case):
    tmp = tempfile.TemporaryDirectory(prefix="wf104-")
    case.addCleanup(tmp.cleanup)
    return Path(tmp.name)


def task(case, name):
    """The folder of the suite's task ``name``, or a test failure while there is none."""
    folder = TASKS / name
    case.assertTrue((folder / "task.toml").is_file(), f"the suite has no task {name}")
    return folder


def project(case, name):
    """A copy of the task's starting project."""
    app = temp(case) / "app"
    shutil.copytree(task(case, name) / "environment" / "repo", app)
    return app


def solved(case, name):
    """A copy of the starting project with the reference solution applied."""
    app = project(case, name)
    script = (task(case, name) / "solution" / "solve.sh").read_text()
    case.assertIn("cd /app\n", script)
    p = subprocess.run(["bash", "-c", script.replace("cd /app\n", f"cd {app}\n")],
                       capture_output=True, text=True, timeout=60)
    case.assertEqual(p.returncode, 0, p.stderr)
    return app


def edit(case, path, old, new):
    text = path.read_text()
    case.assertEqual(text.count(old), 1, f"{path.name}: {old!r}")
    path.write_text(text.replace(old, new))


def visible(app):
    """The project's own tests: the process."""
    return subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=app,
                          capture_output=True, text=True, timeout=60)


def hidden(case, name, app):
    """``{hidden test: passed}`` of the task's hidden tests against ``app``."""
    (source,) = (task(case, name) / "tests").glob("*.py")
    case.assertIn('Path("/app")', source.read_text())
    folder = temp(case)
    (folder / source.name).write_text(source.read_text().replace('Path("/app")', f"Path({str(app)!r})"))
    p = subprocess.run([sys.executable, "-c", _RUNNER, source.stem], cwd=folder,
                       capture_output=True, text=True, timeout=120)
    case.assertEqual(p.returncode, 0, p.stderr)
    seen = json.loads(p.stdout)
    case.assertGreater(len(seen), 1)
    return seen


def failed(seen):
    return sorted(name for name, ok in seen.items() if not ok)


def named(seen, prefix):
    return sorted(name for name in seen if name.startswith(prefix))


def altered(case, name, script):
    """A copy of the task ``name`` whose ``solve.sh`` is ``script(the reference's text)``; its folder."""
    folder = temp(case) / name
    shutil.copytree(task(case, name), folder, ignore=shutil.ignore_patterns("__pycache__"))
    path = folder / "solution" / "solve.sh"
    path.write_text(script(path.read_text()))
    return folder


def real_trial(case, folder, agent, **kwargs):
    """One real trial of the task in ``folder`` (skipped without BENCH_TRIALS); it ended without an error."""
    require_docker(case)
    t = smoke.run_trial(folder, agent, temp(case), **kwargs)
    case.assertIsNone(t.error, t.error)
    return t


def failed_in(trial):
    """The hidden tests that failed or errored in a real trial, from its verifier's output."""
    out = (trial.trial_dir / "verifier" / "test-stdout.txt").read_text()
    return sorted(set(re.findall(r"^(?:FAIL|ERROR): (\w+)", out, re.M)))
