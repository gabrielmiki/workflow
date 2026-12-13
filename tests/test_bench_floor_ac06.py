"""WF-103 AC-06: a measure without a floor gets no verdict, and what an incomplete floor run leaves."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bench_budget_support import BUILD_FAILED, ZERO, budget_line
from bench_floor_support import QUICK, again, costs, entries, entry, first, floor_line, last_report, verdict
from bench_support import ROOT, compare, record_set, row, write_jsonl

INCOMPLETE = "computed in this run, not stored: the floor run is incomplete."
GONE = {"no_result": True}  # an error whose cost is not known: it counts the trial cap


class NoFloor(unittest.TestCase):
    def test_a_measure_missing_in_the_floor_run(self):
        """@ac(WF-103:AC-06)"""
        w, code, _, err, _ = first(self, [{"reward": None, "cost": 1}] * 4 + costs(1, 1, 1, 1))
        self.assertEqual(code, 0, err)
        report = last_report(w)
        self.assertIn("| pass | 0.00 | [0.00, 0.00] | inconclusive |", report)
        self.assertEqual(verdict(self, report, "cost_usd"), "no difference")
        self.assertIsNone(entry(self, w)[1]["floor"]["pass"])

    def test_compare_with_a_null_floor(self):
        """@ac(WF-103:AC-06)"""
        a, b = record_set("A", cost_usd=1.0, tokens=5), record_set("B", cost_usd=0.5, tokens=4)
        try:
            got = compare.compare(a, b, noise_floor={"cost_usd": None})
        except TypeError as e:
            self.fail(f"a null floor is not accepted: {e}")
        r = row(self, got, "cost_usd")
        self.assertEqual((r.diff, r.ci, r.verdict), (-0.5, (-0.5, -0.5), "inconclusive"))
        self.assertEqual(row(self, got, "tokens").verdict, "better")  # absent: 0, as before

    def test_the_compare_command_with_a_null_floor(self):
        """@ac(WF-103:AC-06)"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            a = write_jsonl(tmp / "a.jsonl", record_set("A", cost_usd=1.0))
            b = write_jsonl(tmp / "b.jsonl", record_set("B", cost_usd=0.5))
            (tmp / "f.json").write_text(json.dumps({"cost_usd": None}))
            p = subprocess.run([sys.executable, str(ROOT / "bench" / "compare.py"), str(a), str(b), "--noise-floor",
                                str(tmp / "f.json"), "--out", str(tmp / "r.md")], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("| -0.50 | [-0.50, -0.50] | inconclusive |", (tmp / "r.md").read_text())


class Errors(unittest.TestCase):
    def test_a_lost_pair_of_a_task_that_has_others(self):
        """@ac(WF-103:AC-06)"""
        w, code, out, err, jobs = first(self, [BUILD_FAILED] * 2, level="full")
        self.assertEqual((code, len(jobs)), (0, 25), err)
        self.assertEqual(jobs[:2], ["floor-01-a-t1-r1", "floor-01-a-t1-r1-retry"])
        self.assertIn("floor 01 a t1 r1: error", out.splitlines())
        self.assertEqual(entry(self, w)[1]["pairs"], 5)
        self.assertIn("\n- floor t1 r1 a: the trial could not run; retried: the trial could not run\n", last_report(w))

    def test_a_task_with_no_pair_left(self):
        """@ac(WF-103:AC-06)  What is left is used: one value on a side, so no floor for any measure."""
        w, code, _, err, jobs = first(self, [BUILD_FAILED] * 2)
        self.assertEqual((code, len(jobs), entries(w)), (0, 9, []), err)
        report = last_report(w)
        self.assertTrue(floor_line(report).endswith(f"against itself: 1 pair, {INCOMPLETE}"), report)
        self.assertEqual(verdict(self, report, "cost_usd"), "inconclusive")

    def test_an_incomplete_floor_run_is_the_first_reason_given(self):
        """@ac(WF-103:AC-06)"""
        w, code, _, err, _ = first(self, [BUILD_FAILED] * 2, checks={"t1:checksum": None})
        self.assertEqual(code, 0, err)
        self.assertTrue(floor_line(last_report(w)).endswith(INCOMPLETE), last_report(w))

    def test_an_error_of_the_benchmark_is_not_called_a_refusal(self):
        """@ac(WF-103:AC-06)  Only records that cannot be compared are refused."""
        from bench import record
        for failing in (1, 3):  # the floor's first records, the comparison's first records
            calls, real = [], record.write

            def write(*a, **kw):
                calls.append(1)
                if len(calls) == failing:
                    raise ValueError("a defect")
                return real(*a, **kw)

            with self.subTest(failing), mock.patch.object(record, "write", write), \
                    self.assertRaisesRegex(ValueError, "a defect"):
                first(self, tasks=("t1",))

    def test_a_capped_floor_trial_is_a_result(self):
        """@ac(WF-103:AC-06)"""
        capped = {"cost": 8.0, "harness": {"capped": {"by": "cost", "limit": 8.0}, "human": ZERO, "error": None}}
        w, code, out, err, _ = first(self, [capped])
        self.assertEqual((code, entry(self, w)[1]["pairs"]), (0, 2), err)
        self.assertIn("floor 01 a t1 r1: capped", out.splitlines())
        self.assertIn("\n## Capped trials\n- floor t1 r1 a: cost\n", last_report(w))

    def test_two_sides_that_cannot_be_compared(self):
        """@ac(WF-103:AC-06)"""
        w, code, _, err, jobs = first(self, [{"model": "another-model"}])
        self.assertEqual((code, len(jobs), entries(w), last_report(w)), (2, 4, [], None), err)
        self.assertIn("ab: refused: the noise floor: fingerprints differ in model", err)


class TheRunCap(unittest.TestCase):
    def check(self, outcomes, calls, spent, unstarted):
        w, code, _, err, jobs = first(self, outcomes)
        self.assertEqual((code, len(jobs)), (0, calls), err)
        report = last_report(w)
        self.assertNotIn("| measure |", report)
        self.assertIn(f"\n## Not started: the run cap\n{budget_line(spent)}\n", report)
        got = [line[2:] for line in report.split("## Not started")[1].splitlines() if line.startswith("- ")]
        self.assertEqual(got, unstarted + ["t1 r1 a", "t1 r1 b", "t2 r1 b", "t2 r1 a"])
        return w, report

    def test_a_floor_trial_that_never_starts(self):
        """@ac(WF-103:AC-06)"""
        w, report = self.check(costs(8, 8, 8), 3, 24, ["floor t2 r1 a"])
        self.assertTrue(floor_line(report).endswith(INCOMPLETE))
        self.assertEqual(entries(w), [])

    def test_a_retry_that_is_refused(self):
        """@ac(WF-103:AC-06)"""
        w, report = self.check([*costs(5, 5, 5), GONE], 4, 23, [])
        self.assertTrue(floor_line(report).endswith(INCOMPLETE))
        self.assertEqual(entries(w), [])

    def test_a_refused_retry_of_a_task_that_keeps_a_pair(self):
        """@ac(WF-103:AC-06)  Every task has a pair, and still the floor run did not end."""
        w, code, _, err, jobs = first(self, [*costs(*[1] * 11), GONE], "--run-cap", "20", level="full")
        self.assertEqual((code, len(jobs), entries(w)), (0, 12, []), err)
        self.assertTrue(floor_line(last_report(w)).endswith(f"5 pairs, {INCOMPLETE}"), last_report(w))

    def test_a_whole_floor_with_no_room_left_is_stored(self):
        """@ac(WF-103:AC-06)  The next run starts with the comparison."""
        w, report = self.check(costs(5, 5, 5, 5), 4, 20, [])
        self.assertTrue(floor_line(report).endswith("2 pairs, computed in this run."))
        entry(self, w)
        code, _, err, jobs = again(self, w)
        self.assertEqual((code, jobs), (0, QUICK), err)

    def test_the_floor_runs_spend_counts(self):
        """@ac(WF-103:AC-06)"""
        w, code, _, err, jobs = first(self, costs(4, 4, 4, 4, 4))
        self.assertEqual((code, len(jobs)), (0, 5), err)  # 16 + 8 fits 25, 20 + 8 does not
        self.assertIn(budget_line(20), last_report(w))


if __name__ == "__main__":
    unittest.main()
