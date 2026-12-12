"""WF-102 AC-06: a trial that runs out of time counts as not completed."""

import json
import os
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from bench_budget_support import (APPROVAL, CYCLE, HANG, PAUSE, PERSONA, RESUME, STATUS, ZERO, BudgetEnv, budget_mod,
                                  budget_trial, cancelled_trial)
from bench_record_support import HARNESS, RESULT, build, task, tmpdir, trial
from bench_smoke_support import FAKE_HARBOR, ROOT, make_suite, smoke

LIMIT = 3  # seconds; the trial's real setup on this host takes part of them


class TimeLimit(unittest.TestCase):
    def check(self, hold, **kw):
        env = BudgetEnv(kw.pop("costs", [1.0]), hold=hold, store=APPROVAL + "\n" + PAUSE + "\n")
        begin = time.monotonic()
        record = budget_trial(self, env, work_limit=LIMIT, **kw)
        self.assertLess(time.monotonic() - begin, LIMIT + 3)
        self.assertEqual(record.get("capped"), {"by": "time", "limit": LIMIT})
        self.assertEqual(len(env.stops()), 1)
        self.assertIs(record["human"]["completed"], False)
        self.assertEqual(record["human"]["reason"], ZERO["reason"])
        return env, record

    def test_the_limit_passes_during_the_cycle(self):
        """@ac(WF-102:AC-06)"""
        env, record = self.check(CYCLE)
        self.assertEqual(record["human"], ZERO)
        self.assertEqual(env.started(PERSONA), [])

    def test_the_limit_passes_during_a_persona_call_or_a_resume(self):
        """@ac(WF-102:AC-06)"""
        _, record = self.check(PERSONA)
        self.assertEqual(len(record["human"]["answers"]), 1)
        _, record = self.check(RESUME)
        self.assertEqual(len(record["human"]["answers"]), 2)

    def test_the_limit_holds_without_a_cost_cap(self):
        """@ac(WF-102:AC-06)  And no cost is read in all that time: the one read is the closing one."""
        env, _ = self.check(CYCLE, cost_cap=None)
        self.assertEqual(env.reads, 1)

    def test_a_cost_read_that_hangs_does_not_delay_the_limit(self):
        """@ac(WF-102:AC-06)"""
        env = BudgetEnv([1.0, HANG, 1.0], hold=CYCLE)
        begin = time.monotonic()
        record = budget_trial(self, env, work_limit=LIMIT)
        self.assertLess(time.monotonic() - begin, LIMIT + 3)
        self.assertEqual(record["capped"], {"by": "time", "limit": LIMIT})
        self.assertAlmostEqual(record["usage"]["cost_usd"], 1.0)


class TheCyclesOwnTimeout(unittest.TestCase):
    def test_the_cycle_gets_its_timeout_and_124_is_out_of_time(self):
        """@ac(WF-102:AC-06)"""
        mod = budget_mod(self)
        env = BudgetEnv([1.0], script=[(CYCLE, 124, "PREFLIGHT OK\n")])
        record = budget_trial(self, env)
        cycle = next(c for c in env.execs() if CYCLE in c[1])
        self.assertEqual(cycle[3].get("CYCLE_TIMEOUT"), str(mod.CYCLE_TIMEOUT))
        self.assertEqual(record["capped"], {"by": "time", "limit": mod.CYCLE_TIMEOUT})
        self.assertEqual(record["human"], ZERO)
        self.assertEqual(env.started(PERSONA) + env.started(RESUME) + env.started(STATUS), [])
        self.assertIsNone(record["error"])


class HarborCancels(unittest.TestCase):
    OUT = {"by": "time", "limit": None}

    def check(self, env, record, capped):
        self.assertEqual(record["capped"], capped)
        self.assertEqual(record["human"], ZERO)
        self.assertAlmostEqual(record["usage"]["cost_usd"], 1.0 if capped == self.OUT else 8.0)
        self.assertEqual(len(env.stops()), 1, "the agent was left running in the container")
        self.assertIn(("end", "stop"), env.log, "the stop command did not run to its end")
        done = env.log.index(("end", "stop"))
        self.assertTrue(all(i > done for i in env.started("test -f")), env.log)
        closing = [i for i in env.started("usage") if i > env.stops()[0]]
        self.assertEqual(len(closing), 1, env.log)
        self.assertGreater(closing[0], done)
        self.assertEqual(len(env.started("test -f")), 1)

    def test_during_the_cycle_and_during_a_resume(self):
        """@ac(WF-102:AC-06)"""
        for hold in (CYCLE, RESUME):
            with self.subTest(hold):
                env = BudgetEnv([1.0], hold=hold)
                self.check(env, cancelled_trial(self, env, when=env.holding), self.OUT)

    def test_during_the_stop_the_first_cap_is_kept(self):
        """@ac(WF-102:AC-06)"""
        env = BudgetEnv([8.0], hold=CYCLE, never=True, stop_takes=0.5)
        record = cancelled_trial(self, env, when=env.stopped, stop_wait=2.0)
        self.check(env, record, {"by": "cost", "limit": 8.0})

    def test_the_record_of_a_trial_harbor_timed_out(self):
        """@ac(WF-102:AC-06)"""
        root = tmpdir(self)
        result = {**RESULT, "exception_info": {"exception_type": "AgentTimeoutError", "exception_message": "late"}}
        harness = {**HARNESS, "capped": self.OUT, "human": ZERO, "error": None}
        rec = build(self, trial(root, result=result, harness=harness), task(root))
        self.assertEqual((rec["measures"]["pass"], rec["measures"]["completed"]), (False, False))
        self.assertEqual(rec["capped"], "time")


class TheLimitsNest(unittest.TestCase):
    def test_each_limit_ends_inside_the_next_one(self):
        """@ac(WF-102:AC-06)"""
        mod = budget_mod(self)
        self.assertEqual((mod.CYCLE_TIMEOUT, mod.WORK_LIMIT, mod.STOP_WAIT, mod.COST_POLL), (3240, 3300, 30, 15))
        self.assertLess(mod.CYCLE_TIMEOUT, mod.WORK_LIMIT)
        closing = mod.STOP_WAIT + mod.STORE_TIMEOUT + mod.USAGE_TIMEOUT
        for path in sorted((ROOT / "bench" / "tasks").glob("*/task.toml")):
            conf = tomllib.loads(path.read_text())
            agent, build_ = conf["agent"]["timeout_sec"], conf["environment"]["build_timeout_sec"]
            with self.subTest(path.parent.name):
                self.assertLess(mod.WORK_LIMIT + closing, agent)
                self.assertLess(build_ + agent + closing + conf["verifier"]["timeout_sec"], smoke.TRIAL_TIMEOUT)
                self.assertLess(build_ + conf["verifier"]["timeout_sec"], getattr(smoke, "SMOKE_TIMEOUT", 0))
        self.assertEqual((smoke.TRIAL_TIMEOUT, smoke.SMOKE_TIMEOUT), (5400, 1200))

    def test_a_hung_smoke_trial_has_its_own_limit(self):
        """@ac(WF-102:AC-06)"""
        self.assertTrue(hasattr(smoke, "SMOKE_TIMEOUT"), "smoke has no SMOKE_TIMEOUT")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            suite = make_suite(tmp / "suite")
            (tmp / "plan.json").write_text(json.dumps({"plain-feature:oracle": {"sleep": 30}}))
            env = dict(os.environ, FAKE_HARBOR_PLAN=str(tmp / "plan.json"))
            with mock.patch.object(smoke, "SMOKE_TIMEOUT", 3):
                lines = smoke.check(suite / "plain-feature", tmp / "jobs", FAKE_HARBOR, env=env)
        self.assertEqual(lines, ["plain-feature: oracle: harbor timed out after 3 s"])


if __name__ == "__main__":
    unittest.main()
