"""A stand-in for `harbor run` (WF-97 AC-04): writes Harbor 0.28.0's result layout, no Docker.

Usage, as smoke calls it: fake_harbor.py run -p TASK -a AGENT -o JOBS -q [-m MODEL] [--ak K=V …]
With FAKE_HARBOR_ARGV set, each call appends its argv as one JSON line to that file (WF-98 AC-08).
The outcome comes from the JSON file named by FAKE_HARBOR_PLAN: {"<task>:<agent>": {...}} with
  reward     the verifier's reward, or null (no verifier_result)
  exception  a string put in exception_info, or null
  files      the listing written to agent/files.txt, or null (no file)
  no_result  true: write no result.json
  sleep      seconds to sleep first (a hung Harbor)
  corrupt    a string written as result.json instead of JSON (a truncated file)
  harness    for the harness agent: a dict merged into the agent/harness.json it writes, or
             null for no harness.json
  harness_corrupt  for the harness agent: a string written as agent/harness.json instead
Defaults per agent: oracle reward 1, nop reward 0, the harness agent reward 1 and a harness.json
holding this checkout's HEAD tree of template/.harness/bin with preflight_exit 0, any other agent
a clean listing.
The layout is the one recorded in work/handoffs/harness/evidence/WF-97/prototype-harbor-runs.md.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

HARNESS = "bench.harbor_agents.harness:HarnessAgent"
ROOT = Path(__file__).resolve().parents[1]
CLEAN = ["/", "/app", "/app/wordfreq.py", "/app/test_wordfreq.py", "/usr/local/bin/python3"]


def default(agent):
    if agent == "oracle":
        return {"reward": 1.0}
    if agent == "nop":
        return {"reward": 0.0}
    if agent == HARNESS:
        return {"reward": 1.0}
    return {"reward": None, "files": CLEAN}


def harness_record():
    tree = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD:template/.harness/bin"],
                          capture_output=True, text=True, check=True).stdout.strip()
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return {"ref": "HEAD", "commit": commit, "harness_tree": tree, "mode": "no-model",
            "preflight_exit": 0, "cycle_exit": None}


def main(argv):
    p = argparse.ArgumentParser()
    p.add_argument("verb")
    p.add_argument("-p", dest="task", required=True)
    p.add_argument("-a", dest="agent", required=True)
    p.add_argument("-o", dest="jobs", required=True)
    p.add_argument("-q", action="store_true")
    p.add_argument("-m", dest="model")
    p.add_argument("--ak", action="append", default=[])
    a = p.parse_args(argv)
    if os.environ.get("FAKE_HARBOR_ARGV"):
        with open(os.environ["FAKE_HARBOR_ARGV"], "a") as f:
            f.write(json.dumps(argv) + "\n")
    task = Path(a.task)
    plan = json.loads(Path(os.environ["FAKE_HARBOR_PLAN"]).read_text())
    outcome = plan.get(f"{task.name}:{a.agent}", default(a.agent))
    time.sleep(outcome.get("sleep", 0))

    run_id = uuid.uuid4().hex[:7]  # a new job and trial folder per run, as real Harbor makes
    job = Path(a.jobs) / f"2026-01-01__00-00-00-{run_id}"
    trial = job / f"{task.name}__{run_id}"
    (trial / "agent").mkdir(parents=True, exist_ok=True)
    (trial / "verifier").mkdir(exist_ok=True)
    (job / "result.json").write_text(json.dumps({"schema_version": 1, "n_total_trials": 1}))
    if outcome.get("files") is not None:
        (trial / "agent" / "files.txt").write_text("\n".join(outcome["files"]) + "\n")
    if a.agent == HARNESS and outcome.get("harness", {}) is not None:
        record = {**harness_record(), **outcome.get("harness", {})}
        text = outcome["harness_corrupt"] if "harness_corrupt" in outcome else json.dumps(record)
        (trial / "agent" / "harness.json").write_text(text)
    if outcome.get("no_result"):
        return 1
    reward = outcome.get("reward")
    exc = outcome.get("exception")
    result = {
        "schema_version": 1,
        "task_name": task.name,
        "trial_name": trial.name,
        "verifier_result": None if reward is None else {"rewards": {"reward": reward}},
        "exception_info": None if exc is None else {
            "exception_type": "FakeError", "exception_message": exc,
            "exception_traceback": "Traceback (most recent call last):\nFakeError: " + exc,
            "occurred_at": "2026-01-01T00:00:00"},
    }
    text = outcome["corrupt"] if "corrupt" in outcome else json.dumps(result)
    (trial / "result.json").write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
