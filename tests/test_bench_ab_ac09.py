"""WF-101 AC-09: every record measure has a direction (WF-100 FU-3).  @ac(WF-101:AC-09)"""

import unittest

from bench_ab_support import ROOT  # noqa: F401  (puts the repository on sys.path)
from bench import compare, record


def rec(measures, task="t1", repeat=1, tree="A"):
    return {"task": task, "repeat": repeat,
            "fingerprint": {"model": "m", "harness_tree": tree, "task_hash": "h",
                            "harbor_version": "0.28.0", "machine": "x"},
            "measures": measures}


class Directions(unittest.TestCase):
    def test_every_measure_is_in_exactly_one_table(self):
        """@ac(WF-101:AC-09)"""
        self.assertEqual(compare.HIGHER_IS_BETTER, {"pass", "tests_passed", "completed"})
        lower = getattr(compare, "LOWER_IS_BETTER", None)
        self.assertEqual(lower, set(record.MEASURES) - compare.HIGHER_IS_BETTER)
        self.assertEqual(compare.HIGHER_IS_BETTER & lower, set())

    def test_a_measure_in_neither_table_is_refused(self):
        """@ac(WF-101:AC-09)"""
        a = [rec({"pass": True, "mystery": 1.0})]
        b = [rec({"pass": True, "mystery": 2.0}, tree="B")]
        with self.assertRaises(compare.InvalidMeasure) as ctx:
            compare.compare(a, b)
        self.assertIn("mystery", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
