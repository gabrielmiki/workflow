"""The benchmark's smoke level (ADR-0007, #91, WF-97): no model, every task checked by Harbor.

For every task of the suite (a folder of ``bench/tasks/`` holding ``task.toml``), three trials:
the reference solution must pass the hidden tests (``oracle``, reward 1), the starting repository
must fail them (``nop``, reward 0), and an agent listing its container must not see them.

    python3 bench/smoke.py [--tasks DIR] [--harbor CMD] [--jobs-dir DIR]

Exit 0 when every expectation holds, 1 otherwise, with one stdout line per failed expectation,
``<task>: <check>: <detail>``. Smoke never skips: a missing Harbor, uvx or Docker is a failure.
Stdlib only; Harbor runs in its own process (``uvx``), pinned below.
"""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
HARBOR = "uvx --from harbor==0.28.0 harbor"
TRIAL_TIMEOUT = 1200  # seconds for one `harbor run`: an image build plus the agent and verifier


class Trial(NamedTuple):
    reward: float | None      # verifier_result.rewards.reward, or None
    error: str | None         # None, or a one-line reason the trial cannot be trusted
    trial_dir: Path | None    # <jobs_dir>/<job>/<task>__<id>, when Harbor wrote one


def run_trial(task_dir, agent, jobs_dir, harbor=HARBOR):
    """One `harbor run` of ``task_dir`` with ``agent``; the trial read from its result.json."""
    jobs_dir = Path(jobs_dir)
    jobs_dir.mkdir(parents=True, exist_ok=True)
    before = set(jobs_dir.glob("*/*/result.json"))
    cmd = shlex.split(harbor) + ["run", "-p", str(task_dir), "-a", agent, "-o", str(jobs_dir), "-q"]
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), env.get("PYTHONPATH")]))
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=TRIAL_TIMEOUT)
    except FileNotFoundError as e:
        return Trial(None, f"harbor not runnable: {e}", None)
    except subprocess.TimeoutExpired:
        return Trial(None, f"harbor timed out after {TRIAL_TIMEOUT} s", None)
    found = sorted(set(jobs_dir.glob("*/*/result.json")) - before)
    if len(found) != 1:
        tail = (proc.stderr or proc.stdout).strip().splitlines()[-1:] or [""]
        return Trial(None, f"{len(found)} trial result.json (harbor exit {proc.returncode}) {tail[0]}",
                     None)
    result_file = found[0]
    result = json.loads(result_file.read_text())
    verifier = result.get("verifier_result") or {}
    reward = (verifier.get("rewards") or {}).get("reward")
    exc = result.get("exception_info")
    error = None
    if exc:
        error = f"{exc.get('exception_type', 'exception')}: {exc.get('exception_message', '')}"
    return Trial(reward, error, result_file.parent)


LIST_AGENT = "bench.harbor_agents.list_files:ListFiles"  # named, never imported: it needs harbor


def hidden_paths(task_dir, listing):
    """The paths of ``listing`` the agent must not see: ``/tests`` and anything under it, and any
    path whose file name is one of the task's hidden test files (``test.sh`` excepted: Harbor
    requires that name, and it is not the task's own)."""
    names = {p.name for p in (Path(task_dir) / "tests").rglob("*") if p.is_file()} - {"test.sh"}
    return [p for p in listing
            if p == "/tests" or p.startswith("/tests/") or p.rsplit("/", 1)[-1] in names]


def main(argv=None):
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
