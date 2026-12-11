"""WF-96 AC-05: a missing measure is not zero."""

import unittest

from bench_support import OMIT, compare, record_set, row


def b_tokens(task, repeat):
    if (task, repeat) == ("t1", 1):
        return OMIT  # the key is absent
    if (task, repeat) == ("t2", 2):
        return None  # the key is null
    return 900


class MissingMeasure(unittest.TestCase):
    def test_a_missing_measure_is_left_out_and_counted(self):
        """@ac(WF-96:AC-05)"""
        a = record_set("A", tokens=1000)
        b = record_set("B", tokens=b_tokens)

        comparison = compare.compare(a, b)
        report = compare.render(comparison)

        r = row(self, comparison, "tokens")
        self.assertEqual((r.diff, r.n, r.missing), (-100, 28, 2))
        self.assertIn("2 missing", report)

    def test_a_task_with_no_value_on_one_side_is_dropped_and_counted(self):
        """@ac(WF-96:AC-05) the Description's rule: the task is dropped, its trials count as missing"""
        a = record_set("A", tokens=1000)
        b = record_set("B", tokens=lambda task, repeat: OMIT if task == "t1" else 900)

        r = row(self, compare.compare(a, b), "tokens")

        self.assertEqual((r.diff, r.n, r.missing), (-100, 24, 6))

    def test_a_measure_absent_on_one_side_is_inconclusive_with_no_numbers(self):
        """@ac(WF-96:AC-05) no task has values on both sides: no difference is computed"""
        a = record_set("A", tokens=1000, cost_usd=1.0)
        b = record_set("B", cost_usd=1.0)

        r = row(self, compare.compare(a, b), "tokens")

        self.assertEqual((r.diff, r.ci, r.verdict, r.n, r.missing), (None, None, "inconclusive", 0, 30))

    def test_a_measure_that_is_not_a_finite_number_is_refused(self):
        """@ac(WF-96:AC-05) review F-01: an invalid value is neither missing nor zero"""
        for bad in ("NaN", float("nan"), float("inf"), "abc"):
            with self.subTest(bad=bad):
                b = record_set("B", cost_usd=lambda task, repeat: bad if (task, repeat) == ("t1", 1) else 1.0)

                with self.assertRaises(compare.InvalidMeasure) as raised:
                    compare.compare(record_set("A", cost_usd=1.0), b)

                self.assertIn("cost_usd", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
