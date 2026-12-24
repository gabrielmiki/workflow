"""Fixtures shared by the WF-98 tests (bench/harness_trial.py, the harness agent, smoke's harness check).

Not a test module (``unittest discover`` collects only ``test*.py``).

- ``RecordingEnv``: stands in for Harbor's environment. It records every ``exec`` (command, cwd,
  env) and every upload (destination and the source's bytes at call time), and answers each
  ``exec`` from a script matched by substring.
- ``scratch_install``: the harness exported at a ref and installed with plain-feature's
  ``harness.toml`` into a temporary git repository, as the agent does in the container.
- ``validate_single_review``: the one place the tests reach a private symbol of the installed
  harness (see its docstring).

The step markers: the substring that identifies each container step's one exec. The steps are
the ticket's Terms (WF-98); a step's exec holds its marker and no other step's exec does.
"""

import asyncio
import importlib
import json
import os
import subprocess
import sys
import tempfile
import types
from pathlib import Path

from bench_smoke_support import ROOT, TASK  # noqa: F401  (ROOT is on sys.path from here on)

HARNESS_AGENT = "bench.harbor_agents.harness:HarnessAgent"
SENTINEL = "5e" * 20  # the tree hash the recording env answers for the container's rev-parse
STEPS = {
    "start": "git init",
    "install": "install.py",
    "render": "h render",
    "commit-install": "rev-parse HEAD:.harness/bin",
    "ticket": "work/tickets/BENCH-1.md",
    "preflight": "--preflight-only",
    "list": "-prune",
    "solve": "solve.sh",
}
INSTRUCTION = (TASK / "instruction.md").read_text()


def trial_mod(case):
    """``bench.harness_trial``, or a test failure (not an import error) while it does not exist."""
    try:
        return importlib.import_module("bench.harness_trial")
    except ImportError as e:
        case.fail(f"bench.harness_trial is not importable: {e}")


def host_git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)


def host_rev(spec):
    """The host's ``git rev-parse <spec>``, or None when it does not resolve."""
    p = host_git("rev-parse", "--verify", "--quiet", spec)
    return p.stdout.strip() if p.returncode == 0 else None


class RecordingEnv:
    """A fake Harbor environment. ``script``: ``[(substring, exit code, stdout), …]``; the first
    entry whose substring is in a command answers it; otherwise exit 0 with empty stdout, except
    the container's ``rev-parse HEAD:.harness/bin``, which answers ``SENTINEL``."""

    def __init__(self, script=()):
        self.script = list(script)
        self.calls = []

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        self.calls.append(("exec", command, cwd, dict(env or {})))
        for sub, rc, out in self.script:
            if sub in command:
                return types.SimpleNamespace(return_code=rc, stdout=out, stderr=f"stderr of {sub}")
        out = SENTINEL + "\n" if STEPS["commit-install"] in command else ""
        return types.SimpleNamespace(return_code=0, stdout=out, stderr="")

    async def upload_file(self, source_path, target_path):
        self.calls.append(("upload_file", str(target_path), Path(source_path).read_bytes()))

    async def upload_dir(self, source_dir, target_dir):
        source = Path(source_dir)
        files = {p.relative_to(source).as_posix(): p.read_bytes()
                 for p in sorted(source.rglob("*")) if p.is_file()}
        self.calls.append(("upload_dir", str(target_dir), files))

    def execs(self):
        return [c for c in self.calls if c[0] == "exec"]

    def uploads(self):
        return [c for c in self.calls if c[0] != "exec"]


def run_steps(case, env, *, instruction=INSTRUCTION, ref="HEAD", mode="no-model", model=None,
              task_dir=TASK, **kw):
    """``harness_trial.run`` against ``env``; returns ``(logs_dir, exception or None)``."""
    mod = trial_mod(case)
    tmp = tempfile.TemporaryDirectory(prefix="wf98-logs-")
    case.addCleanup(tmp.cleanup)
    logs = Path(tmp.name)
    try:
        asyncio.run(mod.run(env, instruction, ref=ref, task_dir=Path(task_dir), mode=mode,
                            model=model, logs_dir=logs, **kw))
    except (TypeError, AttributeError, NameError, ImportError):
        raise  # a programming error is never the refusal an AC expects
    except Exception as e:  # the ACs name the message, not the type
        return logs, e
    return logs, None


def harness_json(logs_dir):
    path = Path(logs_dir) / "harness.json"
    return json.loads(path.read_text()) if path.is_file() else None


def _run(cmd, cwd, case):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120)
    case.assertEqual(p.returncode, 0, f"{cmd}: {p.stdout}\n{p.stderr}")
    return p


GIT = ["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost"]


def scratch_install(case, ref="HEAD", config=TASK / "harness.toml", variant=None):
    """The harness at ``ref`` installed into a temporary git repository holding plain-feature's
    starting project, with ``config`` (default plain-feature's ``harness.toml``; the reviewer path mapped from
    ``REVIEWER_TARGET`` to this repository's ``bench/fake_reviewer.py``), rendered and committed.
    With ``variant`` the harness is exported and patched by the production function.
    Returns the repository's path."""
    mod = trial_mod(case)
    tmp = Path(tempfile.mkdtemp(prefix="wf98-scratch-"))
    case.addCleanup(lambda: subprocess.run(["rm", "-rf", str(tmp)]))
    src, repo = tmp / "src", tmp / "repo"
    src.mkdir()
    if variant is None:
        archive = subprocess.run(["git", "-C", str(ROOT), "archive", ref], capture_output=True, check=True)
        subprocess.run(["tar", "-x", "-C", str(src)], input=archive.stdout, check=True)
    else:
        mod._export(ref, src, variant=variant)
    subprocess.run(["cp", "-r", str(TASK / "environment" / "repo"), str(repo)], check=True)
    config = Path(config).read_text()
    case.assertIn(mod.REVIEWER_TARGET, config, "the task config must name the agent's upload path")
    (tmp / "harness.toml").write_text(config.replace(mod.REVIEWER_TARGET, str(ROOT / "bench" / "fake_reviewer.py")))
    _run(["git", "init", "-q", "-b", "main"], repo, case)
    _run([*GIT, "add", "-A"], repo, case)
    _run([*GIT, "commit", "-qm", "start"], repo, case)
    _run([sys.executable, str(src / "install.py"), str(repo), "--ci", "none", "--config",
          str(tmp / "harness.toml")], repo, case)
    _run([sys.executable, ".harness/bin/h", "render"], repo, case)
    _run([*GIT, "add", "-A"], repo, case)
    _run([*GIT, "commit", "-qm", "install harness"], repo, case)
    return repo


# The installed selftest takes ~130 s alone and ~475 s with a dozen at once under /fleet (WF-172
# diagnosis), past the 300 s every other verb gets; a hung selftest still fails, after 30 minutes.
SELFTEST_TIMEOUT = 1800


def h(repo, *args):
    """The installed ``h`` in ``repo``; the process."""
    timeout = SELFTEST_TIMEOUT if args[:1] == ("selftest",) else 300
    return subprocess.run([sys.executable, ".harness/bin/h", *args], cwd=repo, capture_output=True,
                          text=True, timeout=timeout)


REVIEW_PROBE = r"""
import json, sys
from pathlib import Path
sys.path.insert(0, ".harness/bin")
from core.records import config
from commands.review import lenses, review
cfg = config.load(Path.cwd())
head, check_against = sys.argv[1], sys.argv[2]
conf = review.settings(cfg)
data = lenses.run_session(cfg, Path.cwd(), "review this", head, conf=conf, validate=lambda out, sha: [])
print(json.dumps({"data": data, "problems": lenses._validate_single(cfg, data, check_against)}))
"""


def validate_single_review(case, repo, head, check_against):
    """Run the configured ``[review] command`` the way the installed harness runs a review session,
    and validate its output with the installed single-review validation.

    Pinned coupling: this calls the installed harness's ``commands.review.review.settings``,
    ``commands.review.lenses.run_session`` and the private ``lenses._validate_single`` (WF-98
    AC-03). The public route, ``h review review``, needs an ``in_review`` ticket and a forge. A
    rename of any of them inside the harness breaks only this helper.
    Returns ``{"data": <the reviewer's output>, "problems": [...]}``.
    """
    p = subprocess.run([sys.executable, "-c", REVIEW_PROBE, head, check_against], cwd=repo,
                       capture_output=True, text=True, timeout=300,
                       env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"})
    case.assertEqual(p.returncode, 0, p.stdout + p.stderr)
    return json.loads(p.stdout.strip().splitlines()[-1])


def real_trial(case, kwargs, jobs_dir):
    """One real trial of plain-feature with the harness agent (``smoke.run_trial``), or a test
    failure while ``run_trial`` takes no agent kwargs."""
    import inspect

    from bench_smoke_support import smoke
    if "kwargs" not in inspect.signature(smoke.run_trial).parameters:
        case.fail("smoke.run_trial takes no agent kwargs yet")
    return smoke.run_trial(TASK, HARNESS_AGENT, Path(jobs_dir), kwargs=kwargs)
