"""WF-96 AC-01: cost better than the noise floor is reported better."""

import unittest

from bench_support import compare, record_set, row


class CostBetterThanFloor(unittest.TestCase):
    def test_cost_a_dollar_lower_beyond_the_floor_is_better(self):
        """@ac(WF-96:AC-01)"""
        a = record_set("A", cost_usd=2.00)
        b = record_set("B", cost_usd=1.00)

        comparison = compare.compare(a, b, noise_floor={"cost_usd": 0.20})

        r = row(self, comparison, "cost_usd")
        self.assertEqual((r.diff, r.ci, r.verdict, r.n, r.missing),
                         (-1.0, (-1.0, -1.0), "better", 30, 0))

    def test_the_noise_floor_decides_between_better_and_no_difference(self):
        """@ac(WF-96:AC-01) the floor is applied: a 0.10 saving is inside 0.20, beyond 0"""
        a = record_set("A", cost_usd=1.00)
        b = record_set("B", cost_usd=0.90)

        with_floor = row(self, compare.compare(a, b, noise_floor={"cost_usd": 0.20}), "cost_usd")
        without = row(self, compare.compare(a, b), "cost_usd")

        self.assertEqual((with_floor.verdict, without.verdict), ("no difference", "better"))


if __name__ == "__main__":
    unittest.main()
