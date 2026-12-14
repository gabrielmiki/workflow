"""WF-102 AC-09: the caps hold in a real run.

The run is made by hand, once (it spends about $0.55):
``python3 bench/ab.py v1.0 HEAD --level quick --trial-cap 0.50 --run-cap 0.90 --local``, its exit code
written to ``<run folder>/exit.txt``. ``BENCH_CAP_RUN`` names the folder."""

import json
import os
import unittest
from datetime import datetime
from pathlib import Path

from bench_budget_support import LEFT_OUT


class CapRun(unittest.TestCase):
    def folder(self):
        name = os.environ.get("BENCH_CAP_RUN")
        if not name:
            if os.environ.get("BENCH_REQUIRE_MODEL") == "1":
                self.fail("BENCH_REQUIRE_MODEL=1 and no BENCH_CAP_RUN folder")
            raise unittest.SkipTest("BENCH_CAP_RUN names no results folder")
        path = Path(name)
        self.assertTrue(path.is_dir(), path)
        return path

    def test_the_first_trial_is_stopped_at_its_cap_and_the_second_never_starts(self):
        """@ac(WF-102:AC-09)"""
        run = self.folder()
        self.assertEqual((run / "exit.txt").read_text().strip(), "0")
        trials = sorted(p.name for p in (run / "jobs").iterdir() if p.name != "smoke")
        self.assertEqual(trials, ["01-a-plain-feature-r1"])
        (result_file,) = (run / "jobs" / trials[0]).glob("*/*/result.json")
        harness = json.loads((result_file.parent / "agent" / "harness.json").read_text())
        self.assertEqual(harness["capped"], {"by": "cost", "limit": 0.5})
        self.assertIs(harness["human"]["completed"], False)
        self.assertGreaterEqual(harness["usage"]["cost_usd"], 0.5)
        self.assertLessEqual(harness["usage"]["cost_usd"], 1.0)
        result = json.loads(result_file.read_text())
        self.assertIsNone(result["exception_info"])
        self.assertIsNotNone(result["verifier_result"], "the verifier did not run after the stop")
        spent = [datetime.fromisoformat(result["agent_execution"][k].replace("Z", "+00:00"))
                 for k in ("started_at", "finished_at")]
        self.assertLess((spent[1] - spent[0]).total_seconds(), 15 * 60)
        report = (run / "report.md").read_text()
        self.assertNotIn("| measure |", report)
        self.assertIn("\n## Capped trials\n- plain-feature r1 a: cost\n", report)
        self.assertRegex(report, r"\n## Not started: the run cap\nSpent \$0\.\d\d of \$0\.90; a trial may cost \$0\.50\.\n")
        self.assertTrue(report.endswith(f"{LEFT_OUT}\n\n- plain-feature r1 b\n"), report)


if __name__ == "__main__":
    unittest.main()
