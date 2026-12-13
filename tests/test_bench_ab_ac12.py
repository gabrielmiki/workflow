"""WF-101 AC-12: a failed model trial is reported, and the run goes on.  @ac(WF-101:AC-12)

WF-102 changed what a failure is: an infrastructure error is retried once and listed under ``##
Errors`` (its own tests are ``test_bench_budget_ac03.py``), and only Harbor's two timeouts of a
trial's own making are still recorded as they are."""

import json
import re
import unittest

from bench_ab_support import ab_mod, expected_report, records, rev, run, the_run, world, argv

LINE = re.compile(r"^\d\d [ab] ")
GONE = "no result from Harbor; retried: no result from Harbor"


class FailedTrial(unittest.TestCase):
    def go(self, plan_for, *extra):
        ab = ab_mod(self)
        w = world(self, tasks=("t1", "t2"))
        base, head = rev(w.repo, "base"), rev(w.repo, "head")
        (w.tmp / "logs" / "plan.json").write_text(json.dumps(plan_for(base, head)))
        code, out, err = run(self, w, argv(w, "base", "head", "quick", *extra))
        self.assertEqual(code, 0, err)
        self.assertNotIn("boom", err)
        return ab, w, out

    def test_an_exception_counts_and_a_missing_result_drops_the_pair(self):
        """@ac(WF-101:AC-12)"""
        ab, w, out = self.go(lambda base, head: {
            f"t1:model:{base}": {"exception": "boom", "exception_type": "AgentTimeoutError", "reward": None},
            f"t2:model:{head}": {"no_result": True}})
        self.assertNotIn("boom", out)  # no Harbor error text is printed
        self.assertNotIn("AgentTimeoutError", out)
        for line in out.splitlines():
            self.assertTrue(not line.strip() or LINE.match(line) or line.startswith("report: "), line)
        lines = [line for line in out.splitlines() if LINE.match(line)]
        sched = ab.schedule(["t1", "t2"], 1)
        said = {("t1", "a"): "no reward", ("t2", "b"): "error"}
        want = [f"{i:02d} {s} {t} r{k}: " for i, (t, k, s) in enumerate(sched, 1)]
        self.assertEqual(len(lines), 4, out)
        for line, prefix, (t, k, s) in zip(lines, want, sched):
            self.assertTrue(line.startswith(prefix), (line, prefix))
            if (t, s) in said:
                self.assertEqual(line, prefix + said[(t, s)])
            else:
                self.assertRegex(line, re.escape(prefix) + r"reward \S+$")
        run_dir = the_run(self, w)
        a, b = records(run_dir / "a" / "records.jsonl"), records(run_dir / "b" / "records.jsonl")
        self.assertEqual([(r["task"], r["repeat"]) for r in a], [("t1", 1)])
        self.assertEqual([(r["task"], r["repeat"]) for r in b], [("t1", 1)])
        self.assertIsNone(a[0]["measures"]["pass"])
        self.assertEqual((run_dir / "report.md").read_text(), expected_report(w, run_dir, errors=[f"t2 r1 b: {GONE}"]))

    def test_every_trial_without_a_result_still_writes_a_report(self):
        """@ac(WF-101:AC-12)"""
        ab, w, _ = self.go(lambda base, head: {"t1:model": {"no_result": True}, "t2:model": {"no_result": True}},
                          "--run-cap", "100")  # each attempt with no result counts the trial cap
        run_dir = the_run(self, w)
        self.assertEqual((run_dir / "a" / "records.jsonl").read_text(), "")
        self.assertEqual((run_dir / "b" / "records.jsonl").read_text(), "")
        self.assertEqual((run_dir / "report.md").read_text(),
                         expected_report(w, run_dir, errors=[f"{t} r{k} {s}: {GONE}" for t, k, s in
                                                                ab.schedule(["t1", "t2"], 1)]))


    def test_errors_are_listed_in_schedule_order_at_level_full(self):
        """@ac(WF-101:AC-12)  Repeat-major: t1 r1, t2 r1, t1 r2, …"""
        ab_mod(self)
        w = world(self, tasks=("t1", "t2"))
        head = rev(w.repo, "head")
        (w.tmp / "logs" / "plan.json").write_text(json.dumps(
            {f"t1:model:{head}": {"no_result": True}, f"t2:model:{head}": {"no_result": True}}))
        code, _, err = run(self, w, argv(w, level="full"))
        self.assertEqual(code, 0, err)
        run_dir = the_run(self, w)
        errors = [f"{t} r{k} b: {GONE}" for k in (1, 2, 3) for t in ("t1", "t2")]
        self.assertEqual((run_dir / "report.md").read_text(),
                         expected_report(w, run_dir, level="full", errors=errors))


if __name__ == "__main__":
    unittest.main()
