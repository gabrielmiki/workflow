"""Fixtures shared by the WF-126 tests (real model trials: the CLI in the image, the usage reader,
the trial's hand-off to Harbor).

Not a test module (``unittest discover`` collects only ``test*.py``).

- ``assistant`` / ``record``: transcript lines shaped like Claude Code 2.1.346's
  (``work/handoffs/harness/evidence/WF-126/transcript-shape.txt``).
- ``doc``: the usage command's output (``{"files": [{"path", "text"}], "skipped_files": [...]}``).
- ``UsageEnv``: a recording env (``bench_harness_support.RecordingEnv``) whose usage exec answers
  as told (output, an exit code, a raised exception) and whose resume can block until cancelled;
  it records each exec's ``env`` as given (``None`` stays ``None``).
- ``Ctx``: Harbor's agent context, its four fields ``None``; it records every attribute set.
- ``model_trial``: ``harness_trial.run`` in model mode against a ``UsageEnv``.
- ``require_model``: the gate of the real model checks (``BENCH_MODEL_TRIALS=1``;
  ``BENCH_REQUIRE_MODEL=1`` turns a missing flag, credential or Docker into a failure).
- ``image``: the plain-feature image, built once per process.
"""

import asyncio
import importlib
import json
import os
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from bench_harness_support import INSTRUCTION, TASK, RecordingEnv, trial_mod  # noqa: F401
from bench_smoke_support import ROOT, require_docker  # noqa: F401

USAGE_MARK = ".claude/projects"  # the usage command's exec, and no other, names the store
CYCLE = "h cycle BENCH-1"
PAUSE = json.dumps({"type": "human_pause", "ticket": "BENCH-1", "id": "p1", "phase": "normalize",
                    "detail": {"class": "technical", "question": "Which colour?"}})
CRED_VARS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")
AUTH_VAR = {"subscription": "CLAUDE_CODE_OAUTH_TOKEN", "api-key": "ANTHROPIC_API_KEY"}
TOKENS = {"CLAUDE_CODE_OAUTH_TOKEN": "oauth-WF126-11aa22bb33cc", "ANTHROPIC_API_KEY": "apikey-WF126-44dd55ee66ff"}


def usage_mod(case):
    """``bench.usage``, or a test failure (not an import error) while it does not exist."""
    try:
        return importlib.import_module("bench.usage")
    except ImportError as e:
        case.fail(f"bench.usage is not importable: {e}")


# ── transcripts ───────────────────────────────────────────────────────────────────


def assistant(mid, model="claude-sonnet-5-5", *, input=0, cache_write=0, split=None, cache_read=0,
              output=0, text="ok"):
    """One assistant transcript line. ``split``: ``(5m, 1h)`` for ``usage.cache_creation``, or
    ``None`` to leave the split out."""
    usage = {"input_tokens": input, "cache_creation_input_tokens": cache_write,
             "cache_read_input_tokens": cache_read, "output_tokens": output}
    if split is not None:
        usage["cache_creation"] = {"ephemeral_5m_input_tokens": split[0], "ephemeral_1h_input_tokens": split[1]}
    return json.dumps({"type": "assistant", "sessionId": "s1",
                       "message": {"id": mid, "model": model, "role": "assistant", "usage": usage,
                                   "content": [{"type": "text", "text": text}]}})


def record(kind, text="hi"):
    """A user, system or summary line."""
    return json.dumps({"type": kind, "message": {"role": kind, "content": text}})


def text(*lines, final_newline=True):
    return "\n".join(lines) + ("\n" if final_newline else "")


def doc(*texts, skipped=()):
    """The usage command's output for ``texts`` (one file each)."""
    return json.dumps({"files": [{"path": f"s{i}.jsonl", "text": t} for i, t in enumerate(texts)],
                       "skipped_files": [{"path": p, "why": w} for p, w in skipped]})


# ── the trial ─────────────────────────────────────────────────────────────────────


class UsageEnv(RecordingEnv):
    """``usage``: ``("out", stdout)``, ``("rc", code, stderr)`` or ``("raise", exception)``.
    ``block_resume`` / ``block_cycle``: that exec waits until the task is cancelled
    (``blocked`` is set once it runs). ``store``: the signal
    store's content (one open question by default, so the persona and a resume run)."""

    def __init__(self, usage=("out", None), *, block_resume=False, block_cycle=False, store=PAUSE + "\n", script=()):
        super().__init__([("signals.jsonl", 0, store), ("--no-session-persistence", 0, "blue"), *script])
        self.usage = usage
        self.block = "--continue" if block_resume else CYCLE if block_cycle else None
        self.raw = []  # (command, cwd, env as given)
        self.blocked = asyncio.Event() if self.block else None

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        self.raw.append((command, cwd, env, timeout_sec))
        if USAGE_MARK in command:
            self.calls.append(("exec", command, cwd, dict(env or {})))
            kind = self.usage[0]
            if kind == "raise":
                raise self.usage[1]
            if kind == "rc":
                return types.SimpleNamespace(return_code=self.usage[1], stdout="", stderr=self.usage[2])
            out = self.usage[1] if self.usage[1] is not None else doc()
            return types.SimpleNamespace(return_code=0, stdout=out, stderr="")
        if self.block and self.block in command:
            self.calls.append(("exec", command, cwd, dict(env or {})))
            self.blocked.set()
            await asyncio.Event().wait()  # until cancelled
        return await super().exec(command, cwd=cwd, env=env, timeout_sec=timeout_sec, user=user)

    def usage_execs(self):
        return [r for r in self.raw if USAGE_MARK in r[0]]

    def index(self, marker):
        """The position of the first exec holding ``marker``, or None."""
        return next((i for i, r in enumerate(self.raw) if marker in r[0]), None)


class Ctx:
    """Harbor's AgentContext as the trial sees it: four fields, ``None`` by default
    (``evidence/WF-126/harbor-agent-context.txt``); ``sets`` records every assignment."""

    FIELDS = ("cost_usd", "n_input_tokens", "n_cache_tokens", "n_output_tokens")

    def __init__(self):
        object.__setattr__(self, "sets", [])
        for f in self.FIELDS:
            object.__setattr__(self, f, None)

    def __setattr__(self, name, value):
        self.sets.append(name)
        object.__setattr__(self, name, value)

    def values(self):
        return {f: getattr(self, f) for f in self.FIELDS}


def logs_dir(case):
    tmp = tempfile.TemporaryDirectory(prefix="wf126-logs-")
    case.addCleanup(tmp.cleanup)
    return Path(tmp.name)


def trial_kwargs(case, mod, context, auth, environ):
    import inspect
    params = set(inspect.signature(mod.run).parameters)
    if "context" not in params:
        case.fail("harness_trial.run takes no context keyword")
    kwargs = {"context": context}
    if auth is not None:
        kwargs.update(auth=auth, environ=environ)
    return kwargs


def model_trial(case, env, context=None, *, auth=None, environ=None, mode="model"):
    """``harness_trial.run`` against ``env``; returns ``(logs_dir, exception or None)``."""
    mod = trial_mod(case)
    logs = logs_dir(case)
    kwargs = trial_kwargs(case, mod, context, auth, environ)
    try:
        asyncio.run(mod.run(env, INSTRUCTION, ref="HEAD", task_dir=TASK, mode=mode,
                            model="claude-sonnet-5-5" if mode == "model" else None, logs_dir=logs, **kwargs))
    except (TypeError, AttributeError, NameError, ImportError):
        raise
    except Exception as e:
        return logs, e
    return logs, None


def harness_json(logs):
    path = Path(logs) / "harness.json"
    return json.loads(path.read_text()) if path.is_file() else None


# ── real Docker and real model calls ──────────────────────────────────────────────


def credential_args():
    """``-e NAME`` for each credential variable set here: docker reads the value from its own
    environment, so no value is ever on a command line."""
    out = []
    for name in CRED_VARS:
        if os.environ.get(name):
            out += ["-e", name]
    return out


def require_model(case):
    """Gate a real model check (it spends cents). Runs with ``BENCH_MODEL_TRIALS=1``;
    ``BENCH_REQUIRE_MODEL=1`` turns a missing flag, credential or Docker into a failure instead of
    a skip, because a skip is green to ``h trace``."""
    required = os.environ.get("BENCH_REQUIRE_MODEL") == "1"
    if not required and os.environ.get("BENCH_MODEL_TRIALS") != "1":
        raise unittest.SkipTest("real model checks run only with BENCH_MODEL_TRIALS=1")
    if not credential_args():
        if required:
            case.fail("BENCH_REQUIRE_MODEL=1 and no credential (CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY)")
        raise unittest.SkipTest("no credential in the environment")
    flags = {"BENCH_TRIALS": "1", **({"BENCH_REQUIRE_DOCKER": "1"} if required else {})}
    with mock.patch.dict(os.environ, flags):
        require_docker(case)


_IMAGE = {}


def image(case, env=None):
    """The plain-feature image's id, built once per process (``env``: the builder's environment)."""
    key = "default" if env is None else "env"
    if key not in _IMAGE:
        p = subprocess.run(["docker", "build", "-q", str(TASK / "environment")], capture_output=True,
                           text=True, timeout=1800, env=env)
        case.assertEqual(p.returncode, 0, f"docker build failed: {p.stderr[-2000:]}")
        _IMAGE[key] = p.stdout.strip().splitlines()[-1]
    return _IMAGE[key]


def docker_run(case, img, script, *, extra=(), timeout=900):
    """``docker run --rm <extra> <img> sh -c <script>`` (the script as argv: no file holds it)."""
    return subprocess.run(["docker", "run", "--rm", *extra, img, "sh", "-c", script],
                          capture_output=True, text=True, timeout=timeout)
