"""WF-102 AC-04: a successful retry replaces the failed attempt."""

import unittest

from bench_ab_support import expected_report, records
from bench_budget_support import budget_line, costs, go, model_calls, pairs, report, scheduled, the_run

FAILED = {"exception": "boom", "reward": None, "cost": 1}


class Replaced(unittest.TestCase):
    def test_only_the_retry_is_recorded(self):
        """@ac(WF-102:AC-04)"""
        w, code, out, err = go(self, [FAILED, *costs(0.25)])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(model_calls(w)), 5)
        self.assertIn("01 a t1 r1: reward 1.0", out.splitlines())
        self.assertEqual(pairs(self, w), [("t1", 1), ("t2", 1)])
        first = records(the_run(self, w) / "a" / "records.jsonl")[0]
        self.assertEqual(first["measures"]["cost_usd"], 0.25)
        self.assertIsNone(first["error"])
        self.assertEqual(report(self, w), expected_report(w, the_run(self, w)))

    def test_the_failed_attempts_cost_counts_as_spent(self):
        """@ac(WF-102:AC-04)  1 + 7 + 5 + 5 = 18; without the 1 the 4th trial would start."""
        w, code, _, err = go(self, [FAILED, *costs(7, 5, 5)])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(model_calls(w)), 4)
        self.assertEqual(report(self, w), expected_report(
            w, the_run(self, w), unstarted=scheduled(self)[3:], budget=budget_line(18), unfinished=True))


if __name__ == "__main__":
    unittest.main()
