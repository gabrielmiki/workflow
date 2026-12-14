"""Fixtures shared by the WF-97 tests (bench/smoke.py): the Docker rule, real trials, fake suites.

Not a test module (``unittest discover`` collects only ``test*.py``).
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench import smoke  # noqa: E402  (re-exported for the tests)

TASK = ROOT / "bench" / "tasks" / "plain-feature"
SCRIPT = ROOT / "bench" / "smoke.py"
FAKE = ROOT / "tests" / "fake_harbor.py"
FAKE_HARBOR = shlex.join([sys.executable, str(FAKE)])
TIMEOUT = 60  # seconds, for the fake-Harbor runs of the command


def _docker_missing():
    """The first unmet condition for a real trial, or None when all hold."""
    for tool in ("docker", "uvx"):
        if shutil.which(tool) is None:
            return f"{tool} is not on the PATH"
    try:
        info = subprocess.run(["docker", "info"], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"docker info failed: {e}"
    if info.returncode != 0:
        return f"docker info exited {info.returncode}"
    return None


def require_docker(case):
    """Gate a real-trial test (WF-98 AC-09, WF-97 FU-3). It runs only when asked:
    ``BENCH_TRIALS=1``, or ``BENCH_REQUIRE_DOCKER=1``, which also turns a missing Docker into a
    failure. Otherwise it is skipped, even with Docker present: a full ``unittest discover`` on a
    Docker host would spend minutes on real trials and fail offline. The benchmark's own traces
    and gates set the flags; the bench-smoke CI job runs ``smoke.py`` directly."""
    required = os.environ.get("BENCH_REQUIRE_DOCKER") == "1"
    if not required and os.environ.get("BENCH_TRIALS") != "1":
        raise unittest.SkipTest("real Harbor trials run only with BENCH_TRIALS=1")
    missing = _docker_missing()
    if missing is None:
        return
    if required:
        case.fail(f"BENCH_REQUIRE_DOCKER=1 and {missing}")
    raise unittest.SkipTest(f"no real Harbor trial: {missing}")


def trial(case, agent):
    """One real trial of the plain-feature task, in a temporary jobs folder kept for the test."""
    tmp = tempfile.TemporaryDirectory(prefix="wf97-")
    case.addCleanup(tmp.cleanup)
    return smoke.run_trial(TASK, agent, Path(tmp.name))


def make_suite(root, names=("plain-feature",)):
    """A suite of synthetic tasks: task.toml, and the names of the hidden tests and of the solution (no
    content needed). Their control is plain-feature's, which the fake Harbor's listings hold."""
    for name in names:
        task = root / name
        (task / "tests").mkdir(parents=True)
        (task / "solution").mkdir()
        (task / "solution" / "solve.sh").write_text("#!/bin/bash\n")
        (task / "task.toml").write_text('schema_version = "1.4"\n[metadata]\ncontrol = "/app/wordfreq.py"\n')
        (task / "tests" / "test.sh").write_text("#!/bin/bash\n")
        (task / "tests" / "test_wordfreq_hidden.py").write_text("")
    return root


def run_smoke(case, suite, plan, harbor=FAKE_HARBOR):
    """`python3 bench/smoke.py --tasks <suite> --harbor <harbor>` with the fake's plan; the process."""
    plan_file = suite.parent / "plan.json"
    plan_file.write_text(json.dumps(plan))
    env = dict(os.environ, FAKE_HARBOR_PLAN=str(plan_file))
    return subprocess.run([sys.executable, str(SCRIPT), "--tasks", str(suite), "--harbor", harbor,
                           "--jobs-dir", str(suite.parent / "jobs")],
                          capture_output=True, text=True, timeout=TIMEOUT, env=env, cwd=suite.parent)
