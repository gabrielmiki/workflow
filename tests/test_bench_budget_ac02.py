"""WF-102 AC-02: no trial starts past the run cap."""

import unittest

from bench_ab_support import expected_report
from bench_budget_support import budget_line, costs, go, model_calls, pairs, report, scheduled, the_run
from bench_support import compare, record_set, row


class RunCap(unittest.TestCase):
    def check(self, values, started, spent, *extra, run_cap=25, trial_cap=8, kept=()):
        w, code, out, err = go(self, costs(*values), *extra)
        self.assertEqual(code, 0, err)
        due = scheduled(self)
        self.assertEqual(len(model_calls(w)), started, out)
        self.assertEqual(pairs(self, w), list(kept))
        left = due[started:]
        self.assertEqual(report(self, w), expected_report(
            w, the_run(self, w), unstarted=left, unfinished=bool(left),
            budget=budget_line(spent, run_cap, trial_cap)))
        return w

    def test_the_next_trial_could_cross_the_cap(self):
        """@ac(WF-102:AC-02)"""
        w = self.check([7, 7, 6], 3, 20, kept=[("t1", 1)])
        rows = [ln.split("|") for ln in report(self, w).splitlines() if ln.startswith("| ") and ln.count("|") == 7]
        rows = [[c.strip() for c in r] for r in rows if r[1].strip() != "measure"]
        self.assertGreater(len(rows), 10)
        self.assertEqual({r[4] for r in rows}, {"inconclusive"})

    def test_a_trial_that_reaches_the_cap_exactly_starts(self):
        """@ac(WF-102:AC-02)"""
        self.check([5, 6, 6, 1], 4, 18, kept=[("t1", 1), ("t2", 1)])

    def test_a_missing_cost_counts_the_trial_cap(self):
        """@ac(WF-102:AC-02)"""
        self.check([None, None, 1, 1], 4, 18, kept=[("t1", 1), ("t2", 1)])
        self.check([None, None, 2], 3, 18, kept=[("t1", 1)])

    def test_a_negative_cost_counts_the_trial_cap(self):
        """@ac(WF-102:AC-02)  It cannot make room for more trials."""
        self.check([-50, 8, 2], 3, 18, kept=[("t1", 1)])

    def test_a_decimal_sum_equal_to_the_cap_fits(self):
        """@ac(WF-102:AC-02)  0.1 + 0.2 + 0.3 is a little over 0.6 in binary."""
        self.check([0.1, 0.2, 0.05], 3, 0.35, "--trial-cap", "0.3", "--run-cap", "0.6", trial_cap=0.3, run_cap=0.6,
                   kept=[("t1", 1)])

    def test_with_no_complete_pair_there_is_no_table(self):
        """@ac(WF-102:AC-02)"""
        w = self.check([7], 1, 7, "--run-cap", "10", run_cap=10)
        self.assertNotIn("| measure |", report(self, w))


class Unfinished(unittest.TestCase):
    def test_only_the_verdicts_change(self):
        """@ac(WF-102:AC-02)"""
        import inspect
        self.assertIn("unfinished", inspect.signature(compare.compare).parameters)
        a, b = record_set("A", cost_usd=1.0, minutes=5.0), record_set("B", cost_usd=2.0, minutes=5.0)
        whole, part = compare.compare(a, b), compare.compare(a, b, unfinished=True)
        self.assertEqual(row(self, whole, "cost_usd").verdict, "worse")
        for measure in ("cost_usd", "minutes"):
            before, after = row(self, whole, measure), row(self, part, measure)
            self.assertEqual(after.verdict, "inconclusive")
            self.assertEqual((after.diff, after.ci, after.n, after.missing),
                             (before.diff, before.ci, before.n, before.missing))


if __name__ == "__main__":
    unittest.main()
