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
    """Skip a real-trial test without Docker; with BENCH_REQUIRE_DOCKER=1, fail instead."""
    missing = _docker_missing()
    if missing is None:
        return
    if os.environ.get("BENCH_REQUIRE_DOCKER") == "1":
        case.fail(f"BENCH_REQUIRE_DOCKER=1 and {missing}")
    raise unittest.SkipTest(f"no real Harbor trial: {missing}")


def trial(case, agent):
    """One real trial of the plain-feature task, in a temporary jobs folder kept for the test."""
    tmp = tempfile.TemporaryDirectory(prefix="wf97-")
    case.addCleanup(tmp.cleanup)
    return smoke.run_trial(TASK, agent, Path(tmp.name))


def make_suite(root, names=("plain-feature",)):
    """A suite of synthetic tasks: task.toml, and the hidden tests' file names (no content needed)."""
    for name in names:
        task = root / name
        (task / "tests").mkdir(parents=True)
        (task / "task.toml").write_text('schema_version = "1.4"\n')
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
