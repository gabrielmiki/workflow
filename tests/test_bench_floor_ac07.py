"""WF-103 AC-07: fewer than two values on a side give no verdict."""

import unittest

from bench_floor_support import QUICK, first, last_report, verdict
from bench_support import OMIT, compare, record_set, row


def cost(side, usd, tasks=("t1",), repeats=(1,)):
    return record_set(side, tasks=tasks, repeats=repeats, cost_usd=usd)


class FewerThanTwo(unittest.TestCase):
    def check(self, a, b, verdict, diff=-0.5):
        for floor in (None, {"cost_usd": 0.1}, {"cost_usd": 9.0}):
            want = "no difference" if verdict != "inconclusive" and floor == {"cost_usd": 9.0} else verdict
            r = row(self, compare.compare(a, b, floor), "cost_usd")
            self.assertEqual((r.verdict, r.diff, r.ci), (want, diff, (diff, diff)), floor)

    def test_one_against_one(self):
        """@ac(WF-103:AC-07)"""
        self.check(cost("A", 1.0), cost("B", 0.5), "inconclusive")

    def test_one_against_two(self):
        """@ac(WF-103:AC-07)"""
        self.check(cost("A", 1.0), cost("B", 0.5, repeats=(1, 2)), "inconclusive")
        self.check(cost("A", 1.0, repeats=(1, 2)), cost("B", 0.5), "inconclusive")

    def test_two_tasks_with_one_of_the_four_missing(self):
        """@ac(WF-103:AC-07)  Only t1 has both sides."""
        two = ("t1", "t2")
        self.check(cost("A", 1.0, two), cost("B", lambda t, _: 0.5 if t == "t1" else OMIT, two), "inconclusive")

    def test_two_on_each_side_keep_their_verdict(self):
        """@ac(WF-103:AC-07)"""
        self.check(cost("A", 1.0, repeats=(1, 2)), cost("B", 0.5, repeats=(1, 2)), "better")
        self.check(cost("A", 1.0, ("t1", "t2")), cost("B", 0.5, ("t1", "t2")), "better")

    def test_a_quick_run_of_one_task(self):
        """@ac(WF-103:AC-07)"""
        w, code, _, err, jobs = first(self, tasks=("t1",))
        self.assertEqual((code, jobs[2:]), (0, QUICK[:2]), err)
        self.assertEqual(verdict(self, last_report(w), "cost_usd"), "inconclusive")
        self.assertIn("\n- cost_usd: n/a\n", last_report(w))


if __name__ == "__main__":
    unittest.main()
