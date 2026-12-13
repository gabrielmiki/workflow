"""WF-102 AC-01: a trial is stopped at its cost cap."""

import asyncio
import shutil
import subprocess
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from bench_ab_support import TOKENS, aks, expected_report
from bench_budget_support import (APPROVAL, CYCLE, HANG, MISSING, PERSONA, REASON, RESOLVE, RESUME, STATUS, STORE,
                                  ZERO, BudgetEnv, budget_mod, budget_trial, go, model_calls, pairs, report, the_run)
from bench_real_support import PAUSE, TASK, Ctx, assistant, doc, image, require_docker, text, trial_mod
from bench_record_support import HARNESS, build, task, tmpdir, trial

COST = {"by": "cost", "limit": 8.0}


class TheStop(unittest.TestCase):
    def check_stopped(self, env, record):
        self.assertEqual(record.get("capped"), COST)
        self.assertEqual(len(env.stops()), 1, env.log)
        self.assertIs(record["human"]["completed"], False)
        self.assertEqual(record["human"]["reason"], REASON)
        self.assertAlmostEqual(record["usage"]["cost_usd"], 8.0)
        after = env.log[env.stops()[0]:]
        for marker in (CYCLE, PERSONA, RESUME, RESOLVE, STATUS, STORE):
            self.assertFalse([e for e in after if e[0] == "start" and marker in e[1]], marker)
        # The closing reads run once each, and only after the stop command has returned: its later
        # kills would end them.
        self.assertIn(("end", "stop"), env.log, "the stop command did not run to its end")
        done = env.log.index(("end", "stop"))
        closing = [i for i, (what, kind) in enumerate(env.log)
                   if what == "start" and (kind == "usage" or "test -f" in kind) and i > env.stops()[0]]
        self.assertEqual(len(closing), 2, env.log)
        self.assertTrue(all(i > done for i in closing), env.log)
        self.assertIn("test -f", env.log[closing[0]][1])

    def test_under_the_cap_nothing_is_stopped(self):
        """@ac(WF-102:AC-01)"""
        env = BudgetEnv([7.99])
        record = budget_trial(self, env)
        self.assertEqual(env.stops(), [])
        self.assertIn("capped", record)
        self.assertIsNone(record["capped"])

    def test_at_the_cap_during_the_cycle(self):
        """@ac(WF-102:AC-01)"""
        env = BudgetEnv([1.0, 7.99, 8.0], hold=CYCLE)
        record = budget_trial(self, env)
        self.check_stopped(env, record)
        self.assertEqual(env.reads, 4)  # 7.99 stopped nothing: the three, and the closing one
        self.assertEqual(record["human"], ZERO)
        self.assertIsNone(record["cycle_exit"])  # it did not end by itself
        self.assertEqual(env.started(PERSONA) + env.started(STATUS), [])

    def capped_once_held(self, hold, **kw):
        """The cost reaches the cap only once the exec ``hold`` runs."""
        env = BudgetEnv([1.0], hold=hold, store=APPROVAL + "\n" + PAUSE + "\n", **kw)

        async def rise():
            await env.holding.wait()
            env.costs = [8.0]

        real = env.exec

        async def exec_(command, **kw):
            if not getattr(env, "rising", None):
                env.rising = asyncio.ensure_future(rise())
            return await real(command, **kw)

        env.exec = exec_
        record = budget_trial(self, env)
        self.check_stopped(env, record)
        return env, record["human"]

    def test_at_the_cap_during_a_persona_call_the_answers_given_are_kept(self):
        """@ac(WF-102:AC-01)"""
        env, human = self.capped_once_held(PERSONA)
        self.assertEqual([a["pause"] for a in human["answers"]], ["p0"])
        self.assertEqual((human["rounds"], human["persona"]), (0, 0))
        self.assertEqual(env.started(RESUME), [])

    def test_at_the_cap_during_a_resume_the_answers_given_are_kept(self):
        """@ac(WF-102:AC-01)"""
        _, human = self.capped_once_held(RESUME)
        self.assertEqual([a["pause"] for a in human["answers"]], ["p0", "p1"])
        self.assertEqual(human["persona"], 1)

    def test_at_the_cap_during_the_simulated_humans_own_execs(self):
        """@ac(WF-102:AC-01)  The status, the store and the resolve are covered as the model calls are."""
        for hold in (STATUS, STORE, RESOLVE):
            with self.subTest(hold):
                _, human = self.capped_once_held(hold)
                self.assertEqual(human["answers"], [])

    def test_an_exec_that_succeeds_after_the_cap_is_still_a_failed_one(self):
        """@ac(WF-102:AC-01)  No answer is recorded after the stop."""
        _, human = self.capped_once_held(RESOLVE, held_exit=0)
        self.assertEqual(human["answers"], [])

    def test_a_model_without_a_price_does_not_switch_the_cap_off(self):
        """@ac(WF-102:AC-01)  The cost is then unknown, but what can be priced is already at the cap."""
        mixed = doc(text(assistant("m1", output=800_000), assistant("m2", "claude-unknown-9", output=1)))
        env = BudgetEnv([mixed], hold=CYCLE)
        record = budget_trial(self, env)
        self.assertEqual(record["capped"], COST)
        self.assertIsNone(record["usage"]["cost_usd"])
        self.assertEqual(record["usage"]["cost_missing"], "no price for: claude-unknown-9")

    def test_a_cost_read_that_breaks_the_parser_does_not_switch_the_limits_off(self):
        """@ac(WF-102:AC-01)"""
        mod = budget_mod(self)
        real, calls = mod.usage_mod.spent_at_least, []

        def breaks_once(texts):
            calls.append(1)
            if len(calls) == 1:
                raise RecursionError("a transcript no one thought of")
            return real(texts)

        env = BudgetEnv([8.0], hold=CYCLE)
        with mock.patch.object(mod.usage_mod, "spent_at_least", breaks_once):
            self.check_stopped(env, budget_trial(self, env))
        self.assertEqual(len(calls), 2)

    def test_an_exec_that_ignores_the_stop_is_cancelled(self):
        """@ac(WF-102:AC-01)"""
        env = BudgetEnv([8.0], hold=CYCLE, never=True)
        at = {}
        real = env.answer

        async def timed(kind, *a):
            at.setdefault("test -f" if "test -f" in kind else kind, time.monotonic())
            return await real(kind, *a)

        env.answer = timed
        record = budget_trial(self, env, stop_wait=0.5)
        self.check_stopped(env, record)
        self.assertEqual(record["human"], ZERO)
        waited = at["test -f"] - at["stop"]
        self.assertGreaterEqual(waited, 0.45)  # it is given STOP_WAIT from the cap, no more
        self.assertLess(waited, 5)
        self.assertIn("cancelled", [what for what, kind in env.log if CYCLE in kind])

    def test_a_stop_command_that_hangs_is_given_up_after_stop_wait(self):
        """@ac(WF-102:AC-01)"""
        env = BudgetEnv([8.0], hold=CYCLE, stop_takes=60)
        begin = time.monotonic()
        record = budget_trial(self, env, stop_wait=0.5)
        self.assertLess(time.monotonic() - begin, 15)
        self.assertEqual(record["capped"], COST)
        self.assertEqual(record["human"], ZERO)
        self.assertAlmostEqual(record["usage"]["cost_usd"], 8.0)

    def test_a_cost_first_seen_by_the_closing_read_caps_nothing(self):
        """@ac(WF-102:AC-01)"""
        mod = budget_mod(self)
        env = BudgetEnv([8.5], store="")
        with mock.patch.object(mod, "COST_POLL", 3600):
            with mock.patch("bench_budget_support.short", lambda *a, **k: mock.patch.object(mod, "STOP_WAIT", 1.0)):
                record = budget_trial(self, env)
        self.assertEqual(env.reads, 1)
        self.assertIsNone(record["capped"])
        self.assertAlmostEqual(record["usage"]["cost_usd"], 8.5)
        self.assertEqual(env.stops(), [])

    def test_a_trial_that_had_completed_is_not_capped(self):
        """@ac(WF-102:AC-01)  The run had reached in_review when the cap was seen: it ended by itself."""
        mod = budget_mod(self)
        env = BudgetEnv([1.0])
        answer = {"completed": True, "reason": None, "rounds": 1, "scripted": 0, "persona": 0, "answers": []}

        async def drive(*_, **__):
            env.costs = [8.0]
            await env.stopped.wait()
            return dict(answer)

        with mock.patch.object(mod.simulated_human, "drive", drive):
            record = budget_trial(self, env)
        self.assertIsNone(record["capped"])
        self.assertEqual(record["human"], answer)

    def test_an_unreadable_cost_stops_nothing_and_is_read_again(self):
        """@ac(WF-102:AC-01)"""
        env = BudgetEnv([RuntimeError("container not found"), MISSING, 1.0, 8.0], hold=CYCLE)
        self.check_stopped(env, budget_trial(self, env))
        self.assertGreaterEqual(env.reads, 5)  # the four, and the closing one

    def test_without_a_cost_cap_no_cost_is_read_while_it_runs(self):
        """@ac(WF-102:AC-01)"""
        env = BudgetEnv([100.0])
        record = budget_trial(self, env, cost_cap=None)
        self.assertEqual(env.reads, 1)
        self.assertIsNone(record["capped"])

    def test_the_stop_and_the_cost_reads_get_no_credential(self):
        """@ac(WF-102:AC-01)"""
        env = BudgetEnv([1.0, 8.0], hold=CYCLE)
        budget_trial(self, env, auth="subscription", environ=dict(TOKENS))
        mod = budget_mod(self)
        seen = [r for r in env.raw if r[0].startswith(mod.STOP_COMMAND) or r[0] == mod.usage_command()]
        self.assertGreaterEqual(len(seen), 4)  # two cost reads, the stop, the closing read
        for command, _, run_env, timeout in seen:
            self.assertFalse(run_env, command[:40])
            self.assertTrue(timeout, command[:40])
            self.assertFalse([v for v in TOKENS.values() if v in command])

    def test_no_model_mode_writes_the_same_harness_json_as_before(self):
        """@ac(WF-102:AC-01)"""
        record = budget_trial(self, BudgetEnv([8.0]), mode="no-model")
        self.assertEqual(set(record), {"ref", "commit", "harness_tree", "mode", "preflight_exit", "cycle_exit"})


class WhatTheStopSpares(unittest.TestCase):
    def test_the_stop_is_told_the_containers_own_processes(self):
        """@ac(WF-102:AC-01)  Listed before the agent's first exec, so they cannot be its own."""
        mod = budget_mod(self)
        self.assertTrue(hasattr(mod, "PROCESSES_COMMAND"), "nothing lists the container's own processes")
        env = BudgetEnv([8.0], hold=CYCLE, script=[(mod.PROCESSES_COMMAND, 0, "1:17 7:21\n")])
        record = budget_trial(self, env)
        self.assertEqual(record["capped"], COST)
        (stop,) = [r[0] for r in env.raw if r[0].startswith(mod.STOP_COMMAND)]
        self.assertEqual(stop, mod.STOP_COMMAND + " 1:17 7:21")
        self.assertLess(env.started(mod.PROCESSES_COMMAND)[0], env.started(CYCLE)[0])

    def test_a_listing_that_cannot_be_used_fails_the_setup(self):
        """@ac(WF-102:AC-01)  No model call is made that could not be stopped cleanly."""
        mod = budget_mod(self)
        self.assertTrue(hasattr(mod, "PROCESSES_COMMAND"), "nothing lists the container's own processes")
        for rc, out in ((1, ""), (0, "7:21; rm -rf /"), (0, "$(x)")):
            with self.subTest(out=out):
                env = BudgetEnv([0.0], script=[(mod.PROCESSES_COMMAND, rc, out)])
                with self.assertRaises(mod.StepError):
                    budget_trial(self, env)
                self.assertEqual(env.started(CYCLE), [])


class TheAgent(unittest.TestCase):
    def test_the_agent_passes_the_cost_cap_as_a_number(self):
        """@ac(WF-102:AC-01)"""
        base = types.ModuleType("harbor.agents.base")

        class BaseAgent:
            def __init__(self, logs_dir=None, model_name=None, **kwargs):
                self.logs_dir, self.model_name, self.extra = logs_dir, model_name, kwargs

        base.BaseAgent = BaseAgent
        stubs = {"harbor": types.ModuleType("harbor"), "harbor.agents": types.ModuleType("harbor.agents"),
                 "harbor.agents.base": base}
        import importlib

        import bench.harness_trial  # noqa: F401
        for given, want in (({"cost_cap": 8.0}, 8.0), ({"cost_cap": "8.0"}, 8.0), ({"cost_cap": 4}, 4.0), ({}, None)):
            with self.subTest(given):
                sys.modules.pop("bench.harbor_agents.harness", None)
                calls = []

                async def fake_run(*args, **kwargs):
                    calls.append(kwargs)

                try:
                    with mock.patch.dict(sys.modules, stubs):
                        agent_mod = importlib.import_module("bench.harbor_agents.harness")
                        with mock.patch.object(agent_mod.harness_trial, "run", fake_run):
                            agent = agent_mod.HarnessAgent(Path("/tmp/logs"), "m", task_dir="/tmp/t", **given)
                            asyncio.run(agent.run("do it", object(), Ctx()))
                finally:
                    sys.modules.pop("bench.harbor_agents.harness", None)
                # Never shown whole: the kwargs hold this process's environment.
                self.assertTrue("cost_cap" in calls[0], "the agent passes no cost_cap")
                self.assertEqual(calls[0]["cost_cap"], want)
                self.assertNotIsInstance(calls[0]["cost_cap"], str)


class TheRealStop(unittest.TestCase):
    def test_the_stop_command_ends_every_process_and_leaves_the_container_up(self):
        """@ac(WF-102:AC-01)  Real Docker, no model. The container is started as Harbor 0.28.0 starts it:
        its PID 1 is a shell that lives only as long as its own ``sleep infinity``
        (evidence/WF-102/cap-run/container-gone/)."""
        require_docker(self)
        mod = budget_mod(self)
        box = subprocess.run(["docker", "run", "-d", "--network", "none", image(self), "sh", "-c", "sleep infinity"],
                             capture_output=True, text=True, timeout=120, check=True).stdout.strip()
        self.addCleanup(subprocess.run, ["docker", "rm", "-f", box], capture_output=True)

        def sh(script, *flags):
            return subprocess.run(["docker", "exec", *flags, box, "bash", "-c", script], capture_output=True,
                                  text=True, timeout=60)

        spared = ""
        if hasattr(mod, "PROCESSES_COMMAND"):  # what runs before the agent does is the container's own
            listed = sh(mod.PROCESSES_COMMAND)
            self.assertEqual(listed.returncode, 0, listed.stderr)
            spared = " " + listed.stdout.strip()
        sh('setsid sleep 501 & trap "" TERM; sleep 502; sleep 503', "-d")
        listing = 'for p in /proc/[0-9]*; do tr "\\0" " " < $p/cmdline; echo; done'
        deadline = time.monotonic() + 20
        seen = []
        while not {"sleep 501", "sleep 502"} <= set(seen) and time.monotonic() < deadline:
            seen = [ln.strip() for ln in sh(listing).stdout.splitlines()]  # whole command lines
            time.sleep(0.2)
        self.assertLessEqual({"sleep 501", "sleep 502"}, set(seen))
        late = threading.Timer(0.6, sh, ["sleep 504", "-d"])  # an exec that was just being started
        late.start()
        self.assertEqual(sh(mod.STOP_COMMAND + spared).returncode, 0)
        late.join()
        left = sh(listing)
        self.assertEqual(left.returncode, 0, "the container is gone")
        self.assertIn("sleep infinity", left.stdout)
        self.assertNotRegex(left.stdout, r"sleep 50\d")


#: Stands in for Claude Code in the image: it reports a session that cost $0.60 and then goes on and on.
STUB = """
RUN printf '%s\\n' '#!/bin/sh' 'mkdir -p ~/.claude/projects/-app' 'cp /opt/session.jsonl ~/.claude/projects/-app/' \\
    'setsid sleep 700 &' 'sleep 701' > /usr/local/bin/claude-stub && chmod +x /usr/local/bin/claude-stub \\
    && ln -sf /usr/local/bin/claude-stub "$(command -v claude)"
COPY session.jsonl /opt/session.jsonl
"""


class ThroughHarbor(unittest.TestCase):
    def test_a_capped_trial_is_still_verified_by_harbor(self):
        """@ac(WF-102:AC-01)  Real Harbor and Docker, no model: after the stop the container must still
        be there for the closing read and for Harbor's verifier."""
        require_docker(self)
        budget_mod(self)
        from bench import record as record_module
        from bench import smoke
        tmp = tmpdir(self, "wf102-harbor-")
        work = tmp / "plain-feature"
        shutil.copytree(TASK, work)
        with open(work / "environment" / "Dockerfile", "a") as f:
            f.write(STUB)
        (work / "environment" / "session.jsonl").write_text(text(assistant("m1", output=60_000)))
        t = smoke.run_trial(work, smoke.HARNESS_AGENT, tmp / "jobs", model="claude-sonnet-5-5",
                            kwargs={"ref": "HEAD", "mode": "model", "cost_cap": 0.5, "task_dir": str(work)})
        self.assertIsNone(t.error, t.error)
        self.assertEqual(t.reward, 0.0)  # the verifier ran: nothing was built, so the hidden tests fail
        self.assertIsNone(record_module.failure(t.trial_dir))
        self.assertEqual(record_module.capped(t.trial_dir), "cost")
        self.assertAlmostEqual(record_module.cost(t.trial_dir), 0.6)


class TheRecord(unittest.TestCase):
    def test_a_capped_trial_neither_passed_nor_completed_and_keeps_its_cost(self):
        """@ac(WF-102:AC-01)"""
        for by in ("cost", "time"):
            with self.subTest(by):
                root = tmpdir(self)
                harness = {**HARNESS, "capped": {"by": by, "limit": 8.0}, "error": None}
                rec = build(self, trial(root, harness=harness), task(root))
                self.assertEqual(rec.get("capped"), by)
                m = rec["measures"]
                self.assertEqual((m["pass"], m["completed"]), (False, False))
                self.assertEqual((m["cost_usd"], m["tests_passed"]), (0.5, 1.0))

    def test_a_trial_that_was_not_capped_says_so(self):
        """@ac(WF-102:AC-01)"""
        root = tmpdir(self)
        rec = build(self, trial(root), task(root))
        self.assertIn("capped", rec)
        self.assertIsNone(rec["capped"])
        self.assertIs(rec["measures"]["pass"], True)


class TheReport(unittest.TestCase):
    def test_a_capped_trial_stays_in_the_statistics_and_is_listed(self):
        """@ac(WF-102:AC-01)"""
        capped = {"cost": 8.0, "harness": {"capped": COST, "human": ZERO, "error": None}}
        w, code, out, err = go(self, [None, capped])
        self.assertEqual(code, 0, err)
        self.assertIn("02 b t1 r1: capped", out.splitlines())
        self.assertEqual(pairs(self, w), [("t1", 1), ("t2", 1)])
        self.assertEqual(report(self, w), expected_report(w, the_run(self, w), capped=["t1 r1 b: cost"]))
        self.assertTrue(all(aks(c).get("cost_cap") == "8.0" for c in model_calls(w)))


assert HANG and trial_mod  # used by the other files of this ticket

if __name__ == "__main__":
    unittest.main()
