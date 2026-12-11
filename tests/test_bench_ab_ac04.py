"""WF-101 AC-04: smoke decides whether model trials run.  @ac(WF-101:AC-04)"""

import unittest

from bench_ab_support import ab_mod, harbor_calls, model_calls, run, the_run, world, argv


class SmokeGate(unittest.TestCase):
    def test_a_failing_reference_solution_stops_the_run(self):
        """@ac(WF-101:AC-04)"""
        ab_mod(self)
        w = world(self, tasks=("t1", "t2"), plan={"t1:oracle": {"reward": 0.0}})
        code, out, err = run(self, w, argv(w))
        self.assertEqual(code, 1, err)
        self.assertEqual(model_calls(w), [])
        self.assertIn("t1: oracle: reward 0.0, expected 1", out)
        run_dir = the_run(self, w)
        self.assertEqual(list(run_dir.rglob("report.md")), [])
        self.assertTrue((run_dir / "jobs" / "smoke").is_dir())

    def test_level_smoke_runs_smoke_only(self):
        """@ac(WF-101:AC-04)"""
        ab_mod(self)
        w = world(self, tasks=("t1", "t2"))
        code, out, err = run(self, w, argv(w, level="smoke"))
        self.assertEqual(code, 0, err)
        calls = harbor_calls(w)
        self.assertEqual(len(calls), 8)
        self.assertEqual(model_calls(w), [])
        self.assertEqual(list(w.results.rglob("report.md")), [])


if __name__ == "__main__":
    unittest.main()
