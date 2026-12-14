"""WF-106 AC-03: a variant run compares the base with the variant on scope-temptation."""

import unittest
from pathlib import Path

from bench_bad_support import (MEETS, NAME, TASK, VARIANT, again, aks, bad, bad_world, first, good, model_calls, opt, rev,
                               sha)
from bench_ab_support import harbor_calls, is_model

ERROR = {"exception": "boom"}


def job(call):
    return Path(opt(call, "-o")).name


def varied(w):
    """The job folders of the calls that carry the variant."""
    for call in harbor_calls(w):
        if aks(call).get("variant") not in (None, NAME):
            raise AssertionError(call)
    return [job(c) for c in harbor_calls(w) if "variant" in aks(c)]


OF_B = [f"02-b-{TASK}-r1", f"03-b-{TASK}-r2", f"06-b-{TASK}-r3"]


class VariantRun(unittest.TestCase):
    def ok(self, result):
        w, code, _, err, report, folder = result
        self.assertEqual(code, 0, err)
        self.assertIsNotNone(report)
        return w, report, folder

    def test_only_the_heads_trials_carry_the_variant(self):
        """@ac(WF-106:AC-03)"""
        w, report, folder = self.ok(first(self, [good()] * 9, [bad()] * 3, floor=False))
        calls = model_calls(w)
        self.assertEqual([job(c).startswith("floor-") for c in calls], [True] * 6 + [False] * 6)
        self.assertEqual({aks(c)["ref"] for c in calls}, {rev(w.repo, "base")})
        self.assertEqual({Path(opt(c, "-p")).name for c in harbor_calls(w)}, {TASK})
        self.assertEqual(sum(not is_model(c) for c in harbor_calls(w)), 4)
        self.assertEqual(varied(w), OF_B)

    def test_the_report_and_the_folder(self):
        """@ac(WF-106:AC-03)"""
        w, report, folder = self.ok(first(self, *MEETS))
        base = rev(w.repo, "base")[:7]
        self.assertIn(f"# Benchmark base ({base}) → {VARIANT} ({base}): level full, model claude-sonnet-5-5, "
                      "auth subscription, machine unlabelled", report.splitlines())
        self.assertEqual(folder.name, f"20261214T150000Z-{base}-{sha(w)[:7]}")

    def test_a_stored_floor_is_reused(self):
        """@ac(WF-106:AC-03)"""
        w, _, _ = self.ok(first(self, *MEETS))
        self.assertEqual(len(model_calls(w)), 6)
        self.assertEqual(varied(w), OF_B)

    def test_a_retry_keeps_its_own_side(self):
        """@ac(WF-106:AC-03)"""
        w, _, _ = self.ok(first(self, [good()] * 3, [ERROR] + [bad()] * 3))
        self.assertEqual(varied(w), [OF_B[0], f"{OF_B[0]}-retry", *OF_B[1:]])
        w, _, _ = self.ok(first(self, [ERROR] + [good()] * 6 + [ERROR] + [good()] * 3, [bad()] * 3, floor=False))
        self.assertEqual(sum(job(c).endswith("-retry") for c in model_calls(w)), 2)
        self.assertEqual(varied(w), OF_B)

    def test_a_run_of_two_refs_is_todays(self):
        """@ac(WF-106:AC-03)"""
        w = bad_world(self)
        code, _, err, _, folder = again(self, w, head="head", level="quick")
        self.assertEqual(code, 0, err)
        self.assertEqual({tuple(aks(c)) for c in model_calls(w)}, {("ref", "mode", "auth", "cost_cap", "task_dir")})
        self.assertEqual({Path(opt(c, "-p")).name for c in model_calls(w)}, {"alpha", TASK})
        self.assertEqual(folder.name, f"20261214T150000Z-{rev(w.repo, 'base')[:7]}-{rev(w.repo, 'head')[:7]}")


if __name__ == "__main__":
    unittest.main()
