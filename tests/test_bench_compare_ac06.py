"""WF-96 AC-06: pass@1 and pass^3 per task."""

import unittest

from bench_support import compare, record_set

HEADER = "| task | A pass@1 | A pass^3 | B pass@1 | B pass^3 |"


class PassAtOneAndPassCubed(unittest.TestCase):
    def test_two_of_three_passes_give_pass_at_one_067_and_pass_cubed_0(self):
        """@ac(WF-96:AC-06)"""
        a = record_set("A", **{"pass": True})
        b = record_set("B", **{"pass": lambda task, repeat: not (task == "t1" and repeat == 2)})

        report = compare.render(compare.compare(a, b))

        self.assertIn(HEADER, report)
        table = report[report.index(HEADER):]
        self.assertIn("| t1 | 1.00 | 1 | 0.67 | 0 |", table.splitlines())

    def test_pass_cubed_is_na_for_a_task_without_three_pass_values(self):
        """@ac(WF-96:AC-06) the Description's rule: pass^3 needs exactly 3 values"""
        a = record_set("A", **{"pass": True})
        b = record_set("B", **{"pass": lambda task, repeat: None if (task, repeat) == ("t1", 3) else True})

        report = compare.render(compare.compare(a, b))

        self.assertIn("| t1 | 1.00 | 1 | 1.00 | n/a |", report.splitlines())


if __name__ == "__main__":
    unittest.main()
