"""WF-102 AC-05: caps can be set per run."""

import unittest

from bench_ab_support import ab_mod, aks, argv, env_records, harbor_calls, run, run_dirs, tool_records, world
from bench_budget_support import budget_line, costs, go, model_calls, report


class Caps(unittest.TestCase):
    def check(self, values, started, line, cap, *extra, **kw):
        w, code, out, err = go(self, costs(*values), *extra, **kw)
        self.assertEqual(code, 0, err)
        calls = model_calls(w)
        self.assertEqual(len(calls), started, out)
        self.assertEqual({aks(c).get("cost_cap") for c in calls}, {cap})
        self.assertIn(line, report(self, w).splitlines())

    def test_a_quick_run_defaults_to_8_and_25(self):
        """@ac(WF-102:AC-05)"""
        self.check([7, 7, 6], 3, budget_line(20, 25, 8), "8.0")

    def test_a_full_run_defaults_to_8_and_200(self):
        """@ac(WF-102:AC-05)"""
        self.check([8.0] * 24 + [0.5], 25, budget_line(192.5, 200, 8), "8.0",
                   tasks=("t1", "t2", "t3", "t4", "t5"), level="full")

    def test_the_options_replace_the_defaults(self):
        """@ac(WF-102:AC-05)"""
        self.check([3, 3, 1], 3, budget_line(7, 10, 4), "4.0", "--trial-cap", "4", "--run-cap", "10")


class Refused(unittest.TestCase):
    def refuse(self, *extra, names, level="quick"):
        """``names`` must be in the message itself: argparse's usage text lists every option."""
        ab_mod(self)
        w = world(self, tasks=("t1",))
        code, _, err = run(self, w, argv(w, "base", "head", level, *extra))
        self.assertEqual(code, 2, err)
        for name in names:
            self.assertIn(name, err.strip().splitlines()[-1])
        self.assertNotIn("unrecognized arguments", err)
        self.assertEqual((harbor_calls(w), env_records(w), tool_records(w), run_dirs(w)), ([], [], [], []))

    def test_a_cap_that_is_not_a_positive_amount(self):
        """@ac(WF-102:AC-05)"""
        for option in ("--trial-cap", "--run-cap"):
            for value in ("0", "-1", "nan", "inf", "eight"):
                with self.subTest(option, value=value):
                    self.refuse(f"{option}={value}", names=[option])

    def test_a_trial_cap_over_the_run_cap(self):
        """@ac(WF-102:AC-05)"""
        self.refuse("--trial-cap", "30", names=["30.00", "25.00"])

    def test_a_model_with_no_price(self):
        """@ac(WF-102:AC-05)"""
        self.refuse("--model", "claude-unknown-9", names=["claude-unknown-9"])

    def test_smoke_runs_no_model_so_it_needs_no_price(self):
        """@ac(WF-102:AC-05)"""
        w = world(self, tasks=("t1",))
        code, _, err = run(self, w, argv(w, "base", "head", "smoke", "--model", "claude-unknown-9"))
        self.assertEqual(code, 0, err)


if __name__ == "__main__":
    unittest.main()
