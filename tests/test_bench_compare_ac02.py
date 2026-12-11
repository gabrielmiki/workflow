"""WF-96 AC-02: identical results have no difference."""

import unittest

from bench_support import compare, record_set, row

MEASURES = {"pass": True, "tests_passed": 1.0, "completed": True,
            "cost_usd": 1.00, "tokens": 1000, "minutes": 5.0}


class IdenticalResults(unittest.TestCase):
    def test_every_measure_of_identical_sets_has_no_difference(self):
        """@ac(WF-96:AC-02)"""
        comparison = compare.compare(record_set("A", **MEASURES), record_set("B", **MEASURES))

        self.assertEqual({r.measure for r in comparison.rows}, set(MEASURES))
        for measure in MEASURES:
            with self.subTest(measure):
                r = row(self, comparison, measure)
                self.assertEqual((r.diff, r.ci, r.verdict), (0, (0, 0), "no difference"))


if __name__ == "__main__":
    unittest.main()
