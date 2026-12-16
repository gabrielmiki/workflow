"""WF-156 AC-02: the helpers that take a second ref default it to the fixture's ``TIP``."""

import inspect
import unittest

import bench_ab_support
import bench_bad_support
import bench_commit_support
import bench_floor_support
import test_bench_commit_ac07 as ac07  # the module, not its Labels class: that would collect its tests twice


class TheDefaults(unittest.TestCase):
    def test_each_helper_defaults_its_second_ref_to_tip(self):
        """@ac(WF-156:AC-02)"""
        tip = getattr(bench_ab_support, "TIP", None)
        self.assertIsInstance(tip, str, "tests/bench_ab_support.py has no TIP")
        helpers = {
            "bench_ab_support.argv": bench_ab_support.argv,
            "bench_ab_support.expected_report": bench_ab_support.expected_report,
            "bench_floor_support.again": bench_floor_support.again,
            "bench_commit_support.finished": bench_commit_support.finished,
            "test_bench_commit_ac07.Labels.refused": ac07.Labels.refused,
        }
        for name, helper in helpers.items():
            with self.subTest(helper=name):
                self.assertEqual(inspect.signature(helper).parameters["head"].default, tip)
        # the bad-run tests' own helper compares against a variant: it must not follow the rename
        self.assertEqual(inspect.signature(bench_bad_support.again).parameters["head"].default,
                         bench_bad_support.VARIANT)


if __name__ == "__main__":
    unittest.main()
