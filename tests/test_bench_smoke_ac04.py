"""WF-97 AC-04: smoke exits 1, naming the task and the check, when any expectation fails.

Each row of the AC's Examples is one subtest: a synthetic suite, a fake Harbor
(tests/fake_harbor.py) told what to report, and the command's exit code and stdout.
"""

import tempfile
import unittest
from pathlib import Path

from bench_smoke_support import make_suite, run_smoke, smoke

LIST = "bench.harbor_agents.list_files:ListFiles"  # the approved name, spelled out: AC-04 pins it
CLEAN = ["/", "/app", "/app/wordfreq.py"]
PF = "plain-feature"

# (name, task names, plan, exit, task, check)
ROWS = [
    ("all as expected", (PF,), {}, 0, None, None),
    ("oracle 0", (PF,), {f"{PF}:oracle": {"reward": 0.0}}, 1, PF, "oracle"),
    ("oracle errored", (PF,), {f"{PF}:oracle": {"reward": None, "exception": "boom"}}, 1, PF, "oracle"),
    ("oracle no verifier_result", (PF,), {f"{PF}:oracle": {"reward": None}}, 1, PF, "oracle"),
    ("oracle 1 with exception", (PF,), {f"{PF}:oracle": {"reward": 1.0, "exception": "boom"}}, 1, PF, "oracle"),
    ("nop 1", (PF,), {f"{PF}:nop": {"reward": 1.0}}, 1, PF, "nop"),
    ("nop errored", (PF,), {f"{PF}:nop": {"reward": None, "exception": "boom"}}, 1, PF, "nop"),
    ("nop no verifier_result", (PF,), {f"{PF}:nop": {"reward": None}}, 1, PF, "nop"),
    ("nop 0 with exception", (PF,), {f"{PF}:nop": {"reward": 0.0, "exception": "boom"}}, 1, PF, "nop"),
    ("listing under /tests", (PF,), {f"{PF}:{LIST}": {"files": CLEAN + ["/tests/test_wordfreq_hidden.py"]}}, 1, PF, "hidden"),
    ("hidden name in /app", (PF,), {f"{PF}:{LIST}": {"files": CLEAN + ["/app/test_wordfreq_hidden.py"]}}, 1, PF, "hidden"),
    ("no files.txt", (PF,), {f"{PF}:{LIST}": {"files": None}}, 1, PF, "hidden"),
    ("clean listing with exception", (PF,), {f"{PF}:{LIST}": {"files": CLEAN, "exception": "boom"}}, 1, PF, "hidden"),
    ("listing without the app", (PF,), {f"{PF}:{LIST}": {"files": ["/", "/usr"]}}, 1, PF, "hidden"),
    ("second task fails", (PF, "second"), {"second:oracle": {"reward": 0.0}}, 1, "second", "oracle"),
]


class SmokeExitCode(unittest.TestCase):
    def test_each_example_row_gives_its_exit_code_and_names_the_task_and_check(self):
        """@ac(WF-97:AC-04)"""
        for name, names, plan, code, task, check in ROWS:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                suite = make_suite(Path(tmp) / "suite", names)
                p = run_smoke(self, suite, plan)
                self.assertEqual(p.returncode, code, p.stdout + p.stderr)
                lines = p.stdout.splitlines()
                if task is None:
                    self.assertFalse([ln for ln in lines if ln.startswith(f"{PF}:")], p.stdout)
                else:
                    self.assertTrue([ln for ln in lines if ln.startswith(f"{task}: {check}:")],
                                    p.stdout)
                if task == "second":
                    self.assertFalse([ln for ln in lines if ln.startswith(f"{PF}:")], p.stdout)

    def test_an_empty_suite_fails(self):
        """@ac(WF-97:AC-04)"""
        with tempfile.TemporaryDirectory() as tmp:
            suite = Path(tmp) / "suite"
            suite.mkdir()
            p = run_smoke(self, suite, {})
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn("suite: suite: no task", p.stdout.splitlines())

    def test_a_harbor_command_that_does_not_exist_fails_the_oracle_check(self):
        """@ac(WF-97:AC-04)"""
        with tempfile.TemporaryDirectory() as tmp:
            suite = make_suite(Path(tmp) / "suite")
            p = run_smoke(self, suite, {}, harbor=str(Path(tmp) / "no-such-harbor"))
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertTrue([ln for ln in p.stdout.splitlines()
                             if ln.startswith(f"{PF}: oracle:")], p.stdout)

    def test_the_default_harbor_is_pinned_and_the_listing_agent_is_named(self):
        """@ac(WF-97:AC-04)"""
        self.assertEqual(smoke.HARBOR, "uvx --from harbor==0.28.0 harbor")
        self.assertEqual(smoke.LIST_AGENT, LIST)


if __name__ == "__main__":
    unittest.main()
