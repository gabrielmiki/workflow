"""WF-98 AC-07: a failed step stops the trial at that step.  @ac(WF-98:AC-07)"""

import unittest

from bench_harness_support import STEPS, RecordingEnv, harness_json, run_steps


class FailedStep(unittest.TestCase):
    def test_each_failing_step_raises_naming_it_and_nothing_runs_after_it(self):
        """@ac(WF-98:AC-07)"""
        for step, marker in STEPS.items():
            with self.subTest(step=step):
                env = RecordingEnv([(marker, 1, "")])
                logs, err = run_steps(self, env)
                self.assertIsNotNone(err)
                self.assertIn(step, str(err))
                self.assertIn("exit 1", str(err))
                hits = [i for i, c in enumerate(env.calls) if c[0] == "exec" and marker in c[1]]
                self.assertEqual(len(hits), 1, f"the {step} step's exec, once")
                self.assertEqual(hits[0], len(env.calls) - 1, f"something ran after {step}")

    def test_a_failed_preflight_records_it_and_never_applies_the_solution(self):
        """@ac(WF-98:AC-07)"""
        env = RecordingEnv([(STEPS["preflight"], 1, "")])
        logs, err = run_steps(self, env)
        self.assertIn("preflight", str(err))
        self.assertEqual(harness_json(logs)["preflight_exit"], 1)
        self.assertFalse([c for c in env.uploads() if c[1].startswith("/solution")])
        self.assertFalse([c for c in env.execs() if "solve.sh" in c[1]])


if __name__ == "__main__":
    unittest.main()
