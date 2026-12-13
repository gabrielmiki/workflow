"""The benchmark's smoke level (ADR-0007, #91, WF-97): no model, every task checked by Harbor.

For every task of the suite (a folder of ``bench/tasks/`` holding ``task.toml``), four trials:
the reference solution must pass the hidden tests (``oracle``, reward 1), the starting repository
must fail them (``nop``, reward 0), an agent listing its container must not see them (``hidden``),
and the harness agent in no-model mode (WF-98, ``harness``) must install this checkout's harness
unmodified, pass the cycle's preflight and, applying the reference solution, reach reward 1.

    python3 bench/smoke.py [--tasks DIR] [--harbor CMD] [--jobs-dir DIR]

Exit 0 when every expectation holds, 1 otherwise, with one stdout line per failed expectation,
``<task>: <check>: <detail>``. Smoke never skips: a missing Harbor, uvx or Docker is a failure.
Stdlib only; Harbor runs in its own process (``uvx``), pinned below.
"""

import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

if __package__ in (None, ""):  # run as a script: the repository root makes `bench` importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bench import scrub  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
HARBOR = "uvx --from harbor==0.28.0 harbor"
# Seconds for one `harbor run`: past a task's build, agent and verifier limits together, and the
# trial's closing reads, so that it fires only on a Harbor that hangs.
TRIAL_TIMEOUT = 5400
SMOKE_TIMEOUT = 1200  # the same for a smoke trial, which runs no model: the build, the verifier and room
TERM_GRACE = 60  # seconds a timed-out Harbor gets to stop its environment before it is killed


class Trial(NamedTuple):
    reward: float | None      # verifier_result.rewards.reward, or None
    error: str | None         # None, or a one-line reason the trial cannot be trusted
    trial_dir: Path | None    # <jobs_dir>/<job>/<task>__<id>, when Harbor wrote one


def run_trial(task_dir, agent, jobs_dir, harbor=HARBOR, kwargs=None, model=None, env=None, timeout=None):
    """One `harbor run` of ``task_dir`` with ``agent`` (its ``--ak`` ``kwargs`` and ``-m`` ``model``,
    when given); the trial read from its result.json. ``env`` is the base of Harbor's environment
    (default: the process's without any credential variable, WF-101); the repository root is
    prepended to its ``PYTHONPATH``. ``timeout``: its limit in seconds (default ``TRIAL_TIMEOUT``)."""
    timeout = TRIAL_TIMEOUT if timeout is None else timeout
    jobs_dir = Path(jobs_dir)
    jobs_dir.mkdir(parents=True, exist_ok=True)
    before = set(jobs_dir.glob("*/*/result.json"))
    jobs_before = set(jobs_dir.iterdir())
    cmd = shlex.split(harbor) + ["run", "-p", str(task_dir), "-a", agent, "-o", str(jobs_dir), "-q"]
    if model:
        cmd += ["-m", model]
    for key, value in (kwargs or {}).items():
        cmd += ["--ak", f"{key}={value}"]
    env = dict(scrub.without_secrets(os.environ) if env is None else env)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(ROOT), env.get("PYTHONPATH")]))
    try:  # its own process group: a timeout stops Harbor and everything it started (WF-101)
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, env=env, start_new_session=True)
    except FileNotFoundError as e:
        return Trial(None, f"harbor not runnable: {e}", None)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except BaseException as exc:  # a timeout, an interrupt (Ctrl-C reaches only this process), …
        try:
            _stop(proc)
        finally:  # also when a second Ctrl-C cuts the stop short (WF-102)
            _remove_new(jobs_dir, jobs_before)
        if isinstance(exc, subprocess.TimeoutExpired):
            return Trial(None, f"harbor timed out after {timeout} s", None)
        raise
    proc = subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)
    found = sorted(set(jobs_dir.glob("*/*/result.json")) - before)
    if len(found) != 1:
        tail = (proc.stderr or proc.stdout).strip().splitlines()[-1:] or [""]
        return Trial(None, f"{len(found)} trial result.json (harbor exit {proc.returncode}) {tail[0]}",
                     None)
    result_file = found[0]
    try:
        result = json.loads(result_file.read_text())
        if not isinstance(result, dict):
            raise ValueError(f"a JSON {type(result).__name__}, not an object")
        verifier = result.get("verifier_result") or {}
        reward = (verifier.get("rewards") or {}).get("reward")
        exc = result.get("exception_info")
        error = None
        if exc:
            error = f"{exc.get('exception_type', 'exception')}: {exc.get('exception_message', '')}"
    except (OSError, ValueError, AttributeError) as e:  # JSONDecodeError is a ValueError
        return Trial(None, f"unreadable result.json: {e}", result_file.parent)
    return Trial(reward, error, result_file.parent)


def _stop(proc):
    """SIGTERM to Harbor's process group, up to ``TERM_GRACE`` seconds for it to stop its
    environment, then SIGKILL to whatever is left of the group: also when a second Ctrl-C ends the
    wait, because Harbor holds the credential. The pipes are closed, never drained: a process
    outside the group may still hold them."""
    try:
        _signal(proc, signal.SIGTERM)
    finally:
        try:
            _signal(proc, signal.SIGKILL)
        finally:
            for stream in (proc.stdout, proc.stderr):
                if stream:
                    stream.close()


def _signal(proc, sig):
    """``sig`` to the whole group, and up to ``TERM_GRACE`` seconds for Harbor to end."""
    try:
        os.killpg(proc.pid, sig)
        proc.wait(timeout=TERM_GRACE)
    except (ProcessLookupError, subprocess.TimeoutExpired):  # already gone, or still there
        pass


def _remove_new(jobs_dir, before):
    """Removes the job folders this trial created. Anything that escaped Harbor's process group (a
    container with the trial's folders mounted) can still write: with the folders gone, a late
    write lands outside the results. A folder that cannot be removed raises, naming it."""
    failed = []
    for path in sorted(set(Path(jobs_dir).iterdir()) - before):
        record = lambda _f, p, _e: failed.append(p)  # noqa: E731
        shutil.rmtree(path, **({"onexc": record} if sys.version_info >= (3, 12) else {"onerror": record}))
        if path.exists() and str(path) not in failed:
            failed.append(str(path))
    if failed:
        raise RuntimeError("a stopped trial's folders could not be removed; remove them by hand "
                           "before sharing the results: " + ", ".join(map(str, failed)))


LIST_AGENT = "bench.harbor_agents.list_files:ListFiles"  # named, never imported: it needs harbor
HARNESS_AGENT = "bench.harbor_agents.harness:HarnessAgent"


def hidden_paths(task_dir, listing):
    """The paths of ``listing`` the agent must not see: ``/tests`` and anything under it, and any
    path whose file name is one of the task's hidden test files (``test.sh`` excepted: Harbor
    requires that name, and it is not the task's own)."""
    names = {p.name for p in (Path(task_dir) / "tests").rglob("*") if p.is_file()} - {"test.sh"}
    return [p for p in listing
            if p == "/tests" or p.startswith("/tests/") or p.rsplit("/", 1)[-1] in names]


def tasks(suite):
    """The suite's tasks: its folders holding ``task.toml``, in name order."""
    return sorted(p.parent for p in Path(suite).glob("*/task.toml"))


def _trial_failure(trial):
    return trial.error or ("no verifier reward" if trial.reward is None else None)


def _harness_failure(trial, env):
    """Why a no-model harness trial fails smoke, or None. Its ``agent/harness.json`` must hold
    this checkout's ``template/.harness/bin`` tree (installed unmodified) and a passed preflight."""
    why = _trial_failure(trial)
    if why is None and trial.reward != 1.0:
        why = f"reward {trial.reward}, expected 1"
    if why:
        return why
    path = trial.trial_dir / "agent" / "harness.json" if trial.trial_dir else None
    if path is None or not path.is_file():
        return "the harness agent wrote no harness.json"
    try:
        record = json.loads(path.read_text())
        tree, preflight = record.get("harness_tree"), record.get("preflight_exit")
    except (OSError, ValueError, AttributeError) as e:
        return f"unreadable harness.json: {e}"
    want = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD:template/.harness/bin"],
                          capture_output=True, text=True, env=scrub.without_secrets(env)).stdout.strip()
    if tree != want:
        return f"harness_tree {tree}, expected {want or '(unresolved)'}: the installed harness is not HEAD's"
    if preflight != 0:
        return f"preflight_exit {preflight}, expected 0"
    return None


def check(task_dir, jobs_dir, harbor=HARBOR, env=None):
    """The four smoke trials of one task; one ``<task>: <check>: <detail>`` line per failure.
    ``env``: the base of Harbor's environment; any credential variable is removed from it."""
    env = scrub.without_secrets(os.environ if env is None else env)
    task_dir, jobs_dir = Path(task_dir), Path(jobs_dir)
    name = task_dir.name
    lines = []

    for check_name, agent, want in (("oracle", "oracle", 1.0), ("nop", "nop", 0.0)):
        t = run_trial(task_dir, agent, jobs_dir / name / check_name, harbor, env=env, timeout=SMOKE_TIMEOUT)
        why = _trial_failure(t)
        if why is None and t.reward != want:
            why = f"reward {t.reward}, expected {want:g}"
        if why:
            lines.append(f"{name}: {check_name}: {why}")

    t = run_trial(task_dir, LIST_AGENT, jobs_dir / name / "hidden", harbor, env=env, timeout=SMOKE_TIMEOUT)
    listing_file = t.trial_dir / "agent" / "files.txt" if t.trial_dir else None
    if t.error:
        lines.append(f"{name}: hidden: {t.error}")
    elif listing_file is None or not listing_file.is_file():
        lines.append(f"{name}: hidden: the listing agent wrote no files.txt")
    else:
        listing = listing_file.read_text().splitlines()
        seen = hidden_paths(task_dir, listing)
        if "/app/wordfreq.py" not in listing:
            lines.append(f"{name}: hidden: the listing misses /app/wordfreq.py, so it proves nothing")
        elif seen:
            lines.append(f"{name}: hidden: the agent can see {', '.join(seen[:5])}")

    t = run_trial(task_dir, HARNESS_AGENT, jobs_dir / name / "harness", harbor,
                  kwargs={"ref": "HEAD", "mode": "no-model", "task_dir": str(task_dir.resolve())}, env=env,
                  timeout=SMOKE_TIMEOUT)
    why = _harness_failure(t, env)
    if why:
        lines.append(f"{name}: harness: {why}")
    return lines


def main(argv=None):
    import argparse
    import tempfile

    parser = argparse.ArgumentParser(prog="smoke", description=__doc__.split("\n\n")[0])
    parser.add_argument("--tasks", default=str(ROOT / "bench" / "tasks"), help="the suite folder")
    parser.add_argument("--harbor", default=HARBOR, help="the Harbor command (split like a shell)")
    parser.add_argument("--jobs-dir", help="where Harbor writes its jobs (default: a temporary folder)")
    args = parser.parse_args(argv)

    found = tasks(args.tasks)
    if not found:
        print("suite: suite: no task")
        return 1
    with tempfile.TemporaryDirectory(prefix="bench-smoke-") as tmp:
        jobs = Path(args.jobs_dir) if args.jobs_dir else Path(tmp)
        failures = []
        for task in found:
            failures += check(task, jobs, args.harbor)
    for line in failures:
        print(line)
    print(f"smoke: {len(found)} task(s), {len(failures)} failed expectation(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
