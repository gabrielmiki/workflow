"""WF-155 AC-03: the report counts the trials that stopped early on each side.

The records come from ``record.build`` (WF-155 AC-02 lands first): a hand-written record with ``pass``
missing would not tell the early stop from any other missing value.
"""

import copy
import unittest

from bench_record_support import HARNESS, module, task, tmpdir, trial
from bench_support import compare, row

STOPPED = {"completed": False, "reason": "stopped without a question", "rounds": 0, "scripted": 0, "persona": 0,
           "answers": []}
TASK_HEADER = "| task | A pass@1 | A pass^3 | B pass@1 | B pass^3 |"


def side(case, tree, early):
    """Three trials of one task on version ``tree``; ``early``: the repeats that stopped early."""
    root = tmpdir(case)
    where = task(root, name="t1")
    out = []
    for repeat in (1, 2, 3):
        harness = copy.deepcopy(HARNESS)
        harness["harness_tree"] = tree
        if repeat in early:
            harness.update(cycle_exit=3, human=STOPPED, capped=None, error=None)
        folder = trial(root, name=f"r{repeat}", harness=harness)
        out.append(module(case, "record").build(folder, task_dir=where, repeat=repeat, harbor_version="0.28.0",
                                                machine="box"))
    return out


def lines_before_tasks(rendered):
    """The report's lines up to the per-task header."""
    lines = rendered.split("\n")
    return lines[:lines.index(TASK_HEADER)]


class TheCount(unittest.TestCase):
    def test_the_comparison_counts_each_side(self):
        """@ac(WF-155:AC-03)"""
        c = compare.compare(side(self, "tA", {1, 2}), side(self, "tB", set()))
        self.assertEqual(getattr(c, "early_stops", None), {"a": 2, "b": 0})
        c = compare.compare(side(self, "tA", {3}), side(self, "tB", {1, 2, 3}))
        self.assertEqual(getattr(c, "early_stops", None), {"a": 1, "b": 3})

    def test_the_report_says_how_many(self):
        """@ac(WF-155:AC-03)"""
        rendered = compare.render(compare.compare(side(self, "tA", {1, 2}), side(self, "tB", {3})))
        before = lines_before_tasks(rendered)
        self.assertEqual(before[-3:], ["", "Stopped early: A 2, B 1", ""])
        self.assertTrue(before[-4].startswith("| ") and "measure" not in before[-4], before[-4])

    def test_without_early_stops_the_report_is_as_it_was(self):
        """@ac(WF-155:AC-03)"""
        c = compare.compare(side(self, "tA", set()), side(self, "tB", set()))
        self.assertEqual(getattr(c, "early_stops", None), {"a": 0, "b": 0})
        rendered = compare.render(c)
        self.assertNotIn("Stopped early", rendered)
        before = lines_before_tasks(rendered)
        self.assertEqual(before[-1], "")
        self.assertTrue(before[-2].startswith("| "), before[-2])

    def test_a_record_that_does_not_say_counts_as_not_early(self):
        """@ac(WF-155:AC-03)"""
        a, b = side(self, "tA", {1}), side(self, "tB", set())
        a[0].pop("early_stop", None)  # no key: not early
        a[1]["early_stop"] = "true"  # not a bool: not early
        a[2]["early_stop"] = 1
        self.assertEqual(getattr(compare.compare(a, b), "early_stops", None), {"a": 0, "b": 0})


class TheVerdict(unittest.TestCase):
    def test_a_side_left_with_one_value_has_no_verdict(self):
        """@ac(WF-155:AC-03) A has three trials, two stopped early: `pass` has one counted value there"""
        c = compare.compare(side(self, "tA", {1, 2}), side(self, "tB", set()), {"pass": 0.0, "completed": 0.0})
        for measure in ("pass", "completed"):
            with self.subTest(measure=measure):
                r = row(self, c, measure)
                self.assertFalse(r.enough)
                self.assertEqual(r.verdict, "inconclusive")
                self.assertEqual(r.missing, 2)

    def test_the_measures_the_early_stop_keeps_still_have_one(self):
        """@ac(WF-155:AC-03)"""
        c = compare.compare(side(self, "tA", {1, 2}), side(self, "tB", set()))
        r = row(self, c, "tests_passed")
        self.assertTrue(r.enough)
        self.assertEqual(r.missing, 0)
        self.assertEqual(getattr(c, "early_stops", None), {"a": 2, "b": 0})


if __name__ == "__main__":
    unittest.main()
