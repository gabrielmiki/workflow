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


if __name__ == "__main__":
    unittest.main()
