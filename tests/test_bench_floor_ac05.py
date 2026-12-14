"""WF-103 AC-05: the comparison uses the floor, and the report shows it."""

import unittest

from bench_ab_support import PLANTED_AT, argv, floor_section, plant, rev, run, world
from bench_floor_support import again, costs, entry, first, floor_line, floor_mod, last_report, verdict
from bench_budget_support import BUILD_FAILED

COSTS = costs(0.50, 0.10, 0.40, 0.50)  # t1 a, t1 b, t2 b, t2 a: the interval of B - A is [-0.40, -0.10]


class Used(unittest.TestCase):
    def with_floor(self, usd, outcomes=COSTS, **values):
        """A run whose cached cost floor is ``usd``; returns its report."""
        import json
        floor_mod(self)
        w = world(self, tasks=("t1", "t2"), plan={"*:model": outcomes})
        args = argv(w)
        values = {"cost_usd": usd, "minutes_g1": None, **values}
        plant(w, args, w.repo, values)
        self.assertIsNotNone(w.planted, json.dumps(args))
        w.plant = False
        code, _, err = run(self, w, args)
        self.assertEqual(code, 0, err)
        return w, last_report(w)

    def test_a_difference_within_the_floor_is_none(self):
        """@ac(WF-103:AC-05)"""
        w, report = self.with_floor(0.50)
        self.assertIn("| cost_usd | -0.25 | [-0.40, -0.10] | no difference |", report)
        w, report = self.with_floor(0.05)
        self.assertEqual(verdict(self, report, "cost_usd"), "better")

    def test_the_section(self):
        """@ac(WF-103:AC-05)"""
        w, report = self.with_floor(0.50, [*COSTS[:3], {"cost": 8.0, "harness": {"capped": {"by": "cost", "limit": 8.0}}}])
        text = floor_section("base", rev(w.repo, "base"), w.planted.values, f"2 pairs, cached, computed {PLANTED_AT}")
        self.assertIn("\n- pass: 0.00\n", text)
        self.assertIn("\n- cost_usd: 0.50\n", text)
        self.assertIn("\n- minutes_g1: n/a\n", text)
        before, after = report.split(text)
        self.assertTrue(before.splitlines()[-1].startswith("| t2 |"), before)  # after the comparison
        self.assertEqual(after, "\n## Capped trials\n- t2 r1 a: cost\n")

    def test_a_floor_of_one_pair_computed_in_this_run(self):
        """@ac(WF-103:AC-05)"""
        w, code, _, err, _ = first(self, tasks=("t1",))
        self.assertEqual(code, 0, err)
        self.assertEqual(floor_line(last_report(w)),
                         f"base ({rev(w.repo, 'base')[:7]}) against itself: 1 pair, computed in this run.")

    def test_no_pair_at_all(self):
        """@ac(WF-103:AC-05)  The section comes right after the header."""
        w, code, _, err, _ = first(self, [BUILD_FAILED] * 8, tasks=("t1",))
        self.assertEqual(code, 0, err)
        lines = last_report(w).splitlines()
        self.assertEqual(lines[3:5], ["", "## Noise floor"])
        self.assertTrue(lines[5].endswith("against itself: 0 pairs, computed in this run, not stored: "
                                          "the floor run is incomplete."), lines[5])
        self.assertIn("- cost_usd: n/a", lines)

    def test_a_stored_floor_is_applied_exactly(self):
        """@ac(WF-103:AC-05)  What the next run uses is what this one computed, not its two decimals."""
        w, code, _, err, _ = first(self, costs(0.50, 0.504, 0.504, 0.50))
        self.assertEqual(code, 0, err)
        self.assertAlmostEqual(entry(self, w)[1]["floor"]["cost_usd"], 0.004)
        again(self, w, costs(0.50, 0.503, 0.503, 0.50))
        self.assertEqual(verdict(self, last_report(w), "cost_usd"), "no difference")


if __name__ == "__main__":
    unittest.main()
