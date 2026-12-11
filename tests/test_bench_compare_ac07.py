"""WF-96 AC-07: the direction of a measure decides better or worse."""

import unittest

from bench_support import compare, record_set, row

EXAMPLES = [("pass", True, False, "worse"),
            ("tests_passed", 0.50, 1.00, "better"),
            ("completed", True, False, "worse"),
            ("cost_usd", 1.00, 3.00, "worse")]


class Direction(unittest.TestCase):
    def test_the_direction_of_a_measure_decides_better_or_worse(self):
        """@ac(WF-96:AC-07)"""
        for measure, a_value, b_value, verdict in EXAMPLES:
            with self.subTest(measure):
                comparison = compare.compare(record_set("A", **{measure: a_value}),
                                             record_set("B", **{measure: b_value}))

                self.assertEqual(row(self, comparison, measure).verdict, verdict)


if __name__ == "__main__":
    unittest.main()
