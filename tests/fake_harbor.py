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
WF-101 additions:
  `--version` alone prints 0.28.0 and exits FAKE_HARBOR_VERSION_EXIT (default 0).
  FAKE_HARBOR_ENV names a file: each call (the version check too) appends
    {"kind": "version" | "run", "agent", "mode", "vars": {credential variable: value or null}}.
  A model-mode harness trial (--ak mode=model) takes its outcome from "<task>:model:<ref>", then
    "<task>:model", before "<task>:<agent>" (so smoke's no-model harness trial is unaffected).
  model      written as result.json config.agent.model_name (default: the -m value)
  FAKE_HARBOR_ECHO=1: every credential variable set in the environment is written into the
    trial's agent/echo.txt, printed to stderr and appended to the exception message, as a
    misbehaving agent could.
  linger     {"pidfile": P, "after": S, "lock": bool}: a Harbor that will not stop. It ignores SIGTERM, starts a
             child in its own process group (its pid added to P) and one in a new session (as a
             container outlives Harbor) that writes every credential value into the trial's
             agent/late.txt after S seconds, then sleeps. With lock, agent/locked/ holds a file
             in a folder made read-only, so it cannot be removed.
WF-102 additions:
  "*:model": a list in the plan, the outcome of the n-th model-mode call of the run, over the
    agent's defaults (null or past its end: the rules above). The trials run one after another, so a call's place is its line in
    FAKE_HARBOR_ARGV.
  cost       agent_result.cost_usd of a model-mode trial (default 0.5); null: Harbor reported none
  agent_started  false: no agent_execution, as when the environment never built
  exception_type  exception_info's type (default FakeError)
  linger.term  a file written when the lingering Harbor gets SIGTERM (it still does not stop)
WF-103 additions:
  task_checksum  every result.json has one: the outcome's ``checksum``, else the plan's "<task>:checksum",
    else "sum-<task>"; null leaves it out
  FAKE_HARBOR_VERSION  what `--version` prints (default 0.28.0)
WF-104 additions:
  a no-model harness trial writes agent/files.txt too: the outcome's ``files``, a clean listing when it
    has none, no file when it is null
Defaults per agent: oracle reward 1, nop reward 0, the harness agent reward 1 and a harness.json
holding this checkout's HEAD tree of template/.harness/bin with preflight_exit 0, any other agent
a clean listing.
The layout is the one recorded in work/handoffs/harness/evidence/WF-97/prototype-harbor-runs.md.
WF-106 additions:
  A model-mode trial takes its outcome from the list "<task>:variant:<name>" when it has `--ak variant=<name>`,
    else from the list "<task>:base": the n-th such call of the task takes the n-th entry (null: the default).
  tests      written as verifier/test-stdout.txt (absent by default)
  tests_link verifier/test-stdout.txt is a link to this path instead
  append     a newline is added to this file; remove: this file is deleted (a patch changed meanwhile)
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
    # Harbor's own lookups are not the command's subprocesses: they run without the credential
    # variables, so the WF-101 AC-05 environment log sees only what the command hands out.
    env = {k: v for k, v in os.environ.items() if k not in VARS}
    tree = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", "HEAD:template/.harness/bin"],
                          capture_output=True, text=True, check=True, env=env).stdout.strip()
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                            capture_output=True, text=True, check=True, env=env).stdout.strip()
    return {"ref": "HEAD", "commit": commit, "harness_tree": tree, "mode": "no-model",
            "preflight_exit": 0, "cycle_exit": None}


VARS = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN")


def _log_env(kind, agent=None, mode=None):
    if os.environ.get("FAKE_HARBOR_ENV"):
        with open(os.environ["FAKE_HARBOR_ENV"], "a") as f:
            f.write(json.dumps({"kind": kind, "agent": agent, "mode": mode,
                                "vars": {k: os.environ.get(k) for k in VARS}}) + "\n")


def _linger(trial, knob):
    import signal
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], **quiet)
    if knob.get("lock"):  # a folder this user cannot empty, as a container's root-owned files
        locked = trial / "agent" / "locked"
        locked.mkdir()
        (locked / "kept.txt").write_text("kept\n")
        locked.chmod(0o555)
    values = "\n".join(os.environ[k] for k in VARS if os.environ.get(k))
    late = trial / "agent" / "late.txt"
    code = (f"import time\ntime.sleep({knob['after']})\n"
            f"open({str(late)!r}, 'w').write({values!r})\n")
    subprocess.Popen([sys.executable, "-c", code], start_new_session=True, **quiet)
    if knob.get("term"):  # the children were started with SIGTERM ignored and stay so
        signal.signal(signal.SIGTERM, lambda *_: Path(knob["term"]).write_text("SIGTERM"))
    with open(knob["pidfile"], "a") as f:  # last: the test acts once it appears; a line per attempt
        f.write(f"{child.pid}\n")
    end = time.monotonic() + 120
    while time.monotonic() < end:  # a handled signal cuts no sleep short for good
        time.sleep(1)


def _nth_like_this(task, variant):
    """How many model-mode calls of ``task`` with this ``variant`` (None: without one) came before this
    one (its own argv line is already written)."""
    n = -1
    for line in Path(os.environ["FAKE_HARBOR_ARGV"]).read_text().splitlines():
        call = json.loads(line)
        given = [w.split("=", 1)[1] for w in call if w.startswith("variant=")]
        n += "mode=model" in call and Path(call[call.index("-p") + 1]).name == task and (given or [None])[0] == variant
    return n


def _nth_model_call():
    """How many model-mode calls came before this one (its own argv line is already written)."""
    lines = Path(os.environ["FAKE_HARBOR_ARGV"]).read_text().splitlines()
    return sum("mode=model" in json.loads(line) for line in lines) - 1


def main(argv):
    if argv == ["--version"]:
        _log_env("version")
        print(os.environ.get("FAKE_HARBOR_VERSION", "0.28.0"))
        return int(os.environ.get("FAKE_HARBOR_VERSION_EXIT", "0"))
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
    kwargs = dict(kv.split("=", 1) for kv in a.ak)
    _log_env("run", a.agent, kwargs.get("mode"))
    plan = json.loads(Path(os.environ["FAKE_HARBOR_PLAN"]).read_text())
    outcome = plan.get(f"{task.name}:{a.agent}", default(a.agent))
    if kwargs.get("mode") == "model":
        outcome = plan.get(f"{task.name}:model:{kwargs.get('ref')}",
                           plan.get(f"{task.name}:model", outcome))
        variant = kwargs.get("variant")
        listed = plan.get(f"{task.name}:variant:{variant}" if variant else f"{task.name}:base")
        if listed is not None:
            n = _nth_like_this(task.name, variant)
            outcome = listed[n] if n < len(listed) and listed[n] is not None else outcome
        if "*:model" in plan:
            n = _nth_model_call()
            given = plan["*:model"][n] if n < len(plan["*:model"]) else None
            outcome = outcome if given is None else {**default(a.agent), **given}
    echo = [os.environ[k] for k in VARS if os.environ.get(k)] if os.environ.get("FAKE_HARBOR_ECHO") == "1" else []
    time.sleep(outcome.get("sleep", 0))

    run_id = uuid.uuid4().hex[:7]  # a new job and trial folder per run, as real Harbor makes
    job = Path(a.jobs) / f"2026-01-01__00-00-00-{run_id}"
    trial = job / f"{task.name}__{run_id}"
    (trial / "agent").mkdir(parents=True, exist_ok=True)
    (trial / "verifier").mkdir(exist_ok=True)
    (job / "result.json").write_text(json.dumps({"schema_version": 1, "n_total_trials": 1}))
    if echo:
        (trial / "agent" / "echo.txt").write_text("\n".join(echo) + "\n")
        print("agent said: " + " ".join(echo), file=sys.stderr)
    if outcome.get("linger"):
        _linger(trial, outcome["linger"])
    files = outcome.get("files", CLEAN if a.agent == HARNESS and kwargs.get("mode") == "no-model" else None)
    if files is not None:
        (trial / "agent" / "files.txt").write_text("\n".join(files) + "\n")
    if a.agent == HARNESS and outcome.get("harness", {}) is not None:
        record = {**harness_record(), **outcome.get("harness", {})}
        text = outcome["harness_corrupt"] if "harness_corrupt" in outcome else json.dumps(record)
        (trial / "agent" / "harness.json").write_text(text)
    if "tests" in outcome:  # WF-106
        (trial / "verifier" / "test-stdout.txt").write_text(outcome["tests"])
    if "tests_link" in outcome:
        (trial / "verifier" / "test-stdout.txt").symlink_to(outcome["tests_link"])
    if outcome.get("remove"):
        Path(outcome["remove"]).unlink()
    if outcome.get("append"):
        with open(outcome["append"], "a") as f:
            f.write("\n")
    if outcome.get("no_result"):
        return 1
    reward = outcome.get("reward")
    exc = outcome.get("exception")
    if exc is not None and echo:
        exc = exc + " " + " ".join(echo)
    result = {
        "schema_version": 1,
        "task_name": task.name,
        "trial_name": trial.name,
        "config": {"agent": {"model_name": outcome.get("model", a.model)}},
        "verifier_result": None if reward is None else {"rewards": {"reward": reward}},
        "exception_info": None if exc is None else {
            "exception_type": outcome.get("exception_type", "FakeError"), "exception_message": exc,
            "exception_traceback": "Traceback (most recent call last):\nFakeError: " + exc,
            "occurred_at": "2026-01-01T00:00:00"},
    }
    checksum = outcome.get("checksum", plan.get(f"{task.name}:checksum", f"sum-{task.name}"))
    if checksum is not None:
        result["task_checksum"] = checksum
    if kwargs.get("mode") == "model":
        result["agent_result"] = {"cost_usd": outcome.get("cost", 0.5)}
        if outcome.get("agent_started", True):
            result["agent_execution"] = {"started_at": "2026-01-01T00:00:00", "finished_at": "2026-01-01T00:10:00"}
        else:
            result["agent_result"] = result["agent_execution"] = None
    text = outcome["corrupt"] if "corrupt" in outcome else json.dumps(result)
    (trial / "result.json").write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
