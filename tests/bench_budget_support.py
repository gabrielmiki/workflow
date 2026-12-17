"""Fixtures shared by the WF-102 tests (budget caps, time limits, infrastructure errors).

Not a test module (``unittest discover`` collects only ``test*.py``).

- ``cost_doc(usd)``: the usage command's output for a session that cost ``usd``.
- ``BudgetEnv``: a ``UsageEnv`` whose usage reads answer one after another, whose exec named by
  ``hold`` runs until the stop command ends it (or never ends), and which logs when each exec
  starts and ends.
- ``budget_trial``: ``harness_trial.run`` in model mode, its waits shortened.
- ``go``: one run of the ab command with the outcome of each model call scripted.
"""

import asyncio
import contextlib
import json
import types
from unittest import mock

from bench_ab_support import LEFT_OUT, TIP, ab_mod, argv, model_calls, records, run, the_run, world  # noqa: F401
from bench_harness_support import INSTRUCTION, TASK, trial_mod
from bench_real_support import CYCLE, PAUSE, USAGE_MARK, Ctx, UsageEnv, assistant, doc, harness_json, logs_dir, text

PERSONA, RESUME, STATUS, RESOLVE = "--no-session-persistence", "--continue", "state show", "signal resolve"
STORE = "cat work/signals/signals.jsonl"  # the simulated human's read of the store, not the closing copy
HANG = object()  # a usage read that never answers
MISSING = object()  # a usage read that finds no usage
REASON = "stopped at its cap"
ZERO = {"completed": False, "reason": REASON, "rounds": 0, "scripted": 0, "persona": 0, "answers": []}
APPROVAL = json.dumps({"type": "human_pause", "ticket": "BENCH-1", "id": "p0", "phase": "normalize",
                       "detail": {"class": "ac_approval", "question": "Approve?"}})


def cost_doc(usd):
    return doc(text(assistant("m1", output=round(usd * 100_000))))  # sonnet 5.5: $10 a million tokens


class BudgetEnv(UsageEnv):
    """``costs``: the answer of each usage read in turn, the last one repeated: dollars, ``MISSING``,
    ``HANG``, an exception, or the command's whole output as a string. ``hold``: the first exec holding this marker runs until the stop
    command starts, and then exits ``held_exit``; with ``never`` it ignores the stop too. ``stop_takes``: the stop command's own
    duration. An exec past its ``timeout_sec`` ends as Harbor's do, with a RuntimeError.
    ``log``: ``("start" | "end" | "cancelled" | "timeout", kind)``, with kind ``stop``, ``usage`` or the
    command: only an exec that returned has an ``end``."""

    def __init__(self, costs=(0.0,), *, hold=None, never=False, stop_takes=0.05, store=PAUSE + "\n", script=(),
                 held_exit=137):
        super().__init__(store=store, script=script)
        self.costs, self.reads = list(costs), 0
        self.hold, self.never, self.stop_takes, self.held_exit = hold, never, stop_takes, held_exit
        self.stopped = asyncio.Event()
        self.holding = asyncio.Event()
        self.log, self.stop_command = [], None

    def kind(self, command):
        if self.stop_command is not None and command.startswith(self.stop_command):
            return "stop"
        return "usage" if USAGE_MARK in command else command

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        kind = self.kind(command)
        self.log.append(("start", kind))
        try:
            async with asyncio.timeout(timeout_sec):
                got = await self.answer(kind, command, cwd, env, timeout_sec)
        except TimeoutError as exc:
            self.log.append(("timeout", kind))
            raise RuntimeError(f"Command timed out after {timeout_sec} seconds") from exc
        except asyncio.CancelledError:
            self.log.append(("cancelled", kind))
            raise
        self.log.append(("end", kind))
        return got

    async def answer(self, kind, command, cwd, env, timeout_sec):
        if kind == "stop":
            self.raw.append((command, cwd, env, timeout_sec))
            self.stopped.set()
            await asyncio.sleep(self.stop_takes)
            return types.SimpleNamespace(return_code=0, stdout="", stderr="")
        if kind == "usage":
            self.raw.append((command, cwd, env, timeout_sec))
            cost = self.costs[min(self.reads, len(self.costs) - 1)]
            self.reads += 1
            if cost is HANG:
                await asyncio.Event().wait()
            if isinstance(cost, Exception):
                raise cost
            return types.SimpleNamespace(return_code=0, stdout=cost if isinstance(cost, str) else doc() if cost is MISSING
                                         else cost_doc(cost),
                                         stderr="")
        if self.hold and self.hold in command:
            hold, self.hold = self.hold, None
            self.raw.append((command, cwd, env, timeout_sec))
            self.calls.append(("exec", command, cwd, dict(env or {})))
            self.holding.set()
            if self.never:
                await asyncio.Event().wait()
            await self.stopped.wait()
            return types.SimpleNamespace(return_code=self.held_exit, stdout="", stderr=f"ended: {hold}")
        return await super().exec(command, cwd=cwd, env=env, timeout_sec=timeout_sec)

    def started(self, marker):
        return [i for i, (what, kind) in enumerate(self.log) if what == "start" and marker in kind]

    def stops(self):
        return self.started("stop") if self.stop_command is None else \
            [i for i, e in enumerate(self.log) if e == ("start", "stop")]


NEW = ("COST_POLL", "STOP_WAIT", "STOP_COMMAND", "WORK_LIMIT", "CYCLE_TIMEOUT")


def budget_mod(case):
    """``bench.harness_trial`` with the caps of WF-102, or a test failure while they do not exist."""
    import inspect
    mod = trial_mod(case)
    missing = [n for n in NEW if not hasattr(mod, n)]
    if "cost_cap" not in inspect.signature(mod.run).parameters:
        missing.append("run(cost_cap=)")
    if missing:
        case.fail(f"bench.harness_trial has no {', '.join(missing)}")
    return mod


@contextlib.contextmanager
def short(mod, work_limit=60, stop_wait=1.0):
    with mock.patch.object(mod, "COST_POLL", 0.02), mock.patch.object(mod, "STOP_WAIT", stop_wait), \
            mock.patch.object(mod, "WORK_LIMIT", work_limit):
        yield


def start(case, mod, env, logs, *, cost_cap=8.0, mode="model", context=None, **kwargs):
    """The coroutine of one trial."""
    env.stop_command = mod.STOP_COMMAND
    return mod.run(env, INSTRUCTION, ref="HEAD", task_dir=TASK, mode=mode,
                   model="claude-sonnet-5-5" if mode == "model" else None, logs_dir=logs, context=context,
                   cost_cap=cost_cap, **kwargs)


def budget_trial(case, env, *, cost_cap=8.0, work_limit=60, stop_wait=1.0, mode="model", context=None, **kwargs):
    """One whole trial, which must not raise, must end within 30 s and must leave no task behind;
    returns harness.json."""
    mod, logs = budget_mod(case), logs_dir(case)

    async def go_():
        await asyncio.wait_for(start(case, mod, env, logs, cost_cap=cost_cap, mode=mode, context=context,
                                     **kwargs), 30)
        left = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        case.assertEqual(left, [], "the trial left tasks running")

    with short(mod, work_limit, stop_wait):
        asyncio.run(go_())
    return harness_json(logs)


def cancelled_trial(case, env, *, when, cost_cap=8.0, work_limit=60, stop_wait=1.0):
    """One trial cancelled, as Harbor does at its own timeout, once ``when`` (an event of ``env``) is
    set; the cancellation must go on. Returns harness.json."""
    mod, logs = budget_mod(case), logs_dir(case)

    async def go_():
        task = asyncio.create_task(start(case, mod, env, logs, cost_cap=cost_cap, context=Ctx()))
        await asyncio.wait_for(when.wait(), 30)
        task.cancel()
        with case.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(asyncio.shield(task), 30)
        left = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        case.assertEqual(left, [], "the trial left tasks running")

    with short(mod, work_limit, stop_wait):
        asyncio.run(go_())
    return harness_json(logs)


# ── the ab command ────────────────────────────────────────────────────────────────


def go(case, outcomes, *extra, tasks=("t1", "t2"), level="quick"):
    """One run of the command; ``outcomes``: the fake Harbor's answer to each model call in turn.
    Returns ``(world, exit code, stdout, stderr)``."""
    ab_mod(case)
    w = world(case, tasks=tasks, plan={"*:model": list(outcomes)})
    code, out, err = run(case, w, argv(w, "base", TIP, level, *extra))
    return w, code, out, err


def costs(*values):
    return [{"cost": v} for v in values]


def scheduled(case, tasks=("t1", "t2"), repeats=1):
    """``["<task> r<k> <a|b>", …]`` in the order the trials are due."""
    return [f"{t} r{k} {s}" for t, k, s in ab_mod(case).schedule(list(tasks), repeats)]


def report(case, w):
    path = the_run(case, w) / "report.md"
    case.assertTrue(path.is_file(), "no report.md")
    return path.read_text()


def pairs(case, w):
    """The (task, repeat) pairs of each records file, which must be the same on both sides."""
    run_dir = the_run(case, w)
    a, b = ([(r["task"], r["repeat"]) for r in records(run_dir / s / "records.jsonl")] for s in "ab")
    case.assertEqual(a, b)
    return a


def budget_line(spent, run_cap=25, trial_cap=8):
    return f"Spent ${spent:.2f} of ${run_cap:.2f}; a trial may cost ${trial_cap:.2f}."


BUILD_FAILED = {"exception": "boom", "exception_type": "RuntimeError", "reward": None, "agent_started": False,
                "harness": None}
assert CYCLE  # re-exported: the marker of the cycle's exec
