"""WF-96 AC-03: a difference on one noisy task is inconclusive."""

import unittest

from bench_support import compare, noisy_cost_sets, row


class OneNoisyTask(unittest.TestCase):
    def test_a_difference_on_one_noisy_task_is_inconclusive(self):
        """@ac(WF-96:AC-03)"""
        a, b = noisy_cost_sets()

        comparison = compare.compare(a, b, noise_floor={"cost_usd": 0.20})

        r = row(self, comparison, "cost_usd")
        self.assertAlmostEqual(r.diff, 0.40)
        self.assertIsNotNone(r.ci, "no confidence interval")
        lo, hi = r.ci
        self.assertTrue(lo <= 0.20 < hi, f"ci {r.ci} does not straddle the floor 0.20")
        self.assertEqual(r.verdict, "inconclusive")


if __name__ == "__main__":
    unittest.main()
