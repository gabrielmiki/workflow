"""WF-98 AC-08: smoke runs the harness agent on every task.  @ac(WF-98:AC-08)"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bench_harness_support import HARNESS_AGENT
from bench_smoke_support import make_suite, run_smoke

PF = "plain-feature"
H = f"{PF}:{HARNESS_AGENT}"

# (name, task names, plan, task, the start of the failure line after "<task>: harness: ")
ROWS = [
    ("reward 0", (PF,), {H: {"reward": 0.0}}, PF, "reward 0.0, expected 1"),
    ("exception with reward 1", (PF,), {H: {"reward": 1.0, "exception": "boom"}}, PF, "FakeError: boom"),
    ("no verifier reward", (PF,), {H: {"reward": None}}, PF, "no verifier reward"),
    ("no harness.json", (PF,), {H: {"reward": 1.0, "harness": None}}, PF, "no harness.json"),
    ("another tree", (PF,), {H: {"reward": 1.0, "harness": {"harness_tree": "0" * 40}}}, PF, "harness_tree"),
    ("preflight failed", (PF,), {H: {"reward": 1.0, "harness": {"preflight_exit": 1}}}, PF, "preflight_exit"),
    ("second task fails", (PF, "second"), {f"second:{HARNESS_AGENT}": {"reward": 0.0}}, "second",
     "reward 0.0, expected 1"),
]


class SmokeHarnessCheck(unittest.TestCase):
    def _smoke(self, names, plan):
        tmp = tempfile.TemporaryDirectory(prefix="wf98-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        suite = make_suite(root / "suite", names)
        argv_file = root / "argv.jsonl"
        with mock.patch.dict(os.environ, FAKE_HARBOR_ARGV=str(argv_file)):
            p = run_smoke(self, suite, plan)
        calls = [json.loads(line) for line in argv_file.read_text().splitlines()] if argv_file.is_file() else []
        return suite, p, calls

    def test_each_task_gets_one_harness_trial_with_its_arguments(self):
        """@ac(WF-98:AC-08)"""
        suite, p, calls = self._smoke((PF, "second"), {})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        for name in (PF, "second"):
            mine = [c for c in calls if HARNESS_AGENT in c and str(suite / name) in " ".join(c)]
            self.assertEqual(len(mine), 1, f"{name}: {calls}")
            c = mine[0]
            self.assertEqual(c[c.index("-a") + 1], HARNESS_AGENT)
            aks = [c[i + 1] for i, w in enumerate(c) if w == "--ak"]
            self.assertIn("ref=HEAD", aks)
            self.assertIn("mode=no-model", aks)
            self.assertIn(f"task_dir={(suite / name).resolve()}", aks)

    def test_a_failing_harness_trial_fails_smoke_naming_the_task(self):
        """@ac(WF-98:AC-08)"""
        for name, names, plan, task, detail in ROWS:
            with self.subTest(name):
                _, p, _ = self._smoke(names, plan)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                lines = p.stdout.splitlines()
                self.assertTrue([ln for ln in lines if ln.startswith(f"{task}: harness: ") and detail in ln],
                                p.stdout)
                self.assertFalse([ln for ln in lines if ": " in ln and not ln.startswith(f"{task}: harness: ")
                                  and not ln.startswith("smoke: ")], p.stdout)


if __name__ == "__main__":
    unittest.main()
