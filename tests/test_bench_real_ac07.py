"""WF-126 AC-07: the first real quick run records cost and tokens. Reads the results folder named
by BENCH_QUICK_RUN (the hand run of `bench/ab.py v1.0 <head> --level quick`) and the exit.txt
written beside its records from the `h quiet` result."""

import json
import os
import tomllib
import unittest
from pathlib import Path

from bench_real_support import ROOT, require_model


def suite_size():
    return sum(1 for p in (ROOT / "bench" / "tasks").iterdir() if (p / "task.toml").is_file())


class TrialLimits(unittest.TestCase):
    def test_a_trial_has_time_for_a_ticket_cycle_and_harbor_outlasts_its_phases(self):
        """@ac(WF-126:AC-07)"""
        from bench import smoke
        for task in sorted((ROOT / "bench" / "tasks").glob("*/task.toml")):
            conf = tomllib.loads(task.read_text())
            agent = conf["agent"]["timeout_sec"]
            phases = agent + conf["verifier"]["timeout_sec"] + conf["environment"]["build_timeout_sec"]
            with self.subTest(task=task.parent.name):
                self.assertGreaterEqual(agent, 3600)  # an hour a trial: quick is two, under 2 h (NFR-91-05)
                self.assertGreater(smoke.TRIAL_TIMEOUT, phases)


class QuickRun(unittest.TestCase):
    def folder(self):
        require_model(self)
        name = os.environ.get("BENCH_QUICK_RUN")
        if not name:
            if os.environ.get("BENCH_REQUIRE_MODEL") == "1":
                self.fail("BENCH_REQUIRE_MODEL=1 and no BENCH_QUICK_RUN folder")
            raise unittest.SkipTest("BENCH_QUICK_RUN names no results folder")
        path = Path(name)
        self.assertTrue(path.is_dir(), path)
        return path

    def test_the_quick_run_exited_0_and_every_record_has_cost_and_tokens(self):
        """@ac(WF-126:AC-07)"""
        run = self.folder()
        from bench import ab
        with self.subTest("exit code"):
            self.assertEqual((run / "exit.txt").read_text().strip(), "0")
        tasks, repeats = ab.LEVELS["quick"]
        n = min(tasks, suite_size()) * repeats
        for side in ("a", "b"):
            records = [json.loads(ln) for ln in (run / side / "records.jsonl").read_text().splitlines() if ln.strip()]
            with self.subTest(side=side, clause="count"):
                self.assertEqual(len(records), n, side)
            for r in records:
                for measure in ("cost_usd", "tokens"):
                    with self.subTest(side=side, measure=measure):
                        value = r["measures"].get(measure)
                        self.assertIsInstance(value, (int, float), (side, measure))
                        self.assertGreater(value, 0, (side, measure))
        report = (run / "report.md").read_text()
        for measure in ("cost_usd", "tokens"):
            with self.subTest(report=measure):
                rows = [ln for ln in report.splitlines() if ln.startswith(f"| {measure} |")]
                self.assertEqual(len(rows), 1, measure)
                self.assertTrue(rows[0].rstrip().endswith("| none |"), rows[0])


if __name__ == "__main__":
    unittest.main()
