"""WF-102 AC-03: an infrastructure error is retried once, then excluded."""

import re
import unittest
from pathlib import Path

from bench_ab_support import aks, expected_report, opt, task_of
from bench_budget_support import (BUILD_FAILED, budget_line, costs, go, model_calls, pairs, report, scheduled, the_run)

LINE = re.compile(r"^\d\d [ab] ")
RAN = "the trial could not run"


class Retried(unittest.TestCase):
    def test_an_error_twice_leaves_the_pair_out_and_the_run_goes_on(self):
        """@ac(WF-102:AC-03)"""
        w, code, out, err = go(self, [BUILD_FAILED, BUILD_FAILED])
        self.assertEqual(code, 0, err)
        due = scheduled(self)
        calls = model_calls(w)
        self.assertEqual(len(calls), 5, out)
        self.assertEqual([task_of(c) for c in calls[:2]], ["t1", "t1"])
        self.assertEqual(aks(calls[0]), aks(calls[1]))  # the same trial, right after
        first, second = (Path(opt(c, "-o")) for c in calls[:2])
        self.assertEqual((first.name, second.name), ("01-a-t1-r1", "01-a-t1-r1-retry"))
        self.assertEqual(first.parent, second.parent)
        lines = [ln for ln in out.splitlines() if LINE.match(ln)]
        self.assertEqual(len(lines), 4, out)
        self.assertEqual(lines[0], "01 a t1 r1: error")
        self.assertNotIn("boom", out + err)
        self.assertEqual(pairs(self, w), [("t2", 1)])
        self.assertEqual(report(self, w), expected_report(
            w, the_run(self, w), errors=[f"{due[0]}: {RAN}; retried: {RAN}"]))

    def test_a_build_that_failed_counts_nothing_as_spent(self):
        """@ac(WF-102:AC-03)  8 + 8 + 1 = 17: the 4th trial starts only if the two failures count 0."""
        w, code, out, err = go(self, [BUILD_FAILED, BUILD_FAILED, *costs(8, 8, 1)])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(model_calls(w)), 5, out)

    def test_an_attempt_with_no_result_counts_the_trial_cap(self):
        """@ac(WF-102:AC-03)  8 + 0.5 + 8 + 1 = 17.5: the 4th trial does not start."""
        w, code, out, err = go(self, [{"no_result": True}, *costs(0.5, 8, 1)])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(model_calls(w)), 4, out)
        self.assertIn(budget_line(17.5), report(self, w).splitlines())

    def test_two_different_errors_are_both_given(self):
        """@ac(WF-102:AC-03)"""
        w, code, _, err = go(self, [{"no_result": True}, BUILD_FAILED])
        self.assertEqual(code, 0, err)
        self.assertEqual(report(self, w), expected_report(
            w, the_run(self, w), errors=[f"t1 r1 a: no result from Harbor; retried: {RAN}"]))

    def test_a_retry_that_does_not_fit_the_run_cap_does_not_start(self):
        """@ac(WF-102:AC-03)"""
        failed = {"exception": "boom", "reward": None, "cost": 6}
        w, code, out, err = go(self, [*costs(7, 7), failed])
        self.assertEqual(code, 0, err)
        due = scheduled(self)
        self.assertEqual(len(model_calls(w)), 3, out)
        self.assertEqual(pairs(self, w), [("t1", 1)])
        self.assertEqual(report(self, w), expected_report(
            w, the_run(self, w), errors=[f"{due[2]}: {RAN}; not retried: the run cap"], unstarted=due[3:],
            budget=budget_line(20), unfinished=True))

    def test_the_last_trials_refused_retry_leaves_the_run_unfinished(self):
        """@ac(WF-102:AC-03)"""
        failed = {"exception": "boom", "reward": None, "cost": 6}
        w, code, _, err = go(self, [*costs(5, 6, 6), failed])
        self.assertEqual(code, 0, err)
        self.assertEqual(report(self, w), expected_report(
            w, the_run(self, w), errors=[f"{scheduled(self)[3]}: {RAN}; not retried: the run cap"], unfinished=True))


if __name__ == "__main__":
    unittest.main()
