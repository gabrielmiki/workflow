"""WF-97 AC-04: smoke exits 1, naming the task and the check, when any expectation fails.

Each row of the AC's Examples is one subtest: a synthetic suite, a fake Harbor
(tests/fake_harbor.py) told what to report, and the command's exit code and stdout.
"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import subprocess
import sys

from bench_smoke_support import FAKE_HARBOR, SCRIPT, TIMEOUT, make_suite, run_smoke, smoke

LIST = "bench.harbor_agents.list_files:ListFiles"  # the approved name, spelled out: AC-04 pins it
CLEAN = ["/", "/app", "/app/wordfreq.py"]
PF = "plain-feature"

# (name, task names, plan, exit, task, check)
ROWS = [
    ("all as expected", (PF,), {}, 0, None, None),
    ("oracle 0", (PF,), {f"{PF}:oracle": {"reward": 0.0}}, 1, PF, "oracle"),
    ("oracle errored", (PF,), {f"{PF}:oracle": {"reward": None, "exception": "boom"}}, 1, PF, "oracle"),
    ("oracle no verifier_result", (PF,), {f"{PF}:oracle": {"reward": None}}, 1, PF, "oracle"),
    ("oracle writes no result.json", (PF,), {f"{PF}:oracle": {"no_result": True}}, 1, PF, "oracle"),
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

    def test_a_missing_result_is_named_and_the_later_checks_still_run(self):
        """@ac(WF-97:AC-04) no result.json is an error line, not a crash that skips the rest"""
        with tempfile.TemporaryDirectory() as tmp:
            suite = make_suite(Path(tmp) / "suite")
            p = run_smoke(self, suite, {f"{PF}:oracle": {"no_result": True},
                                        f"{PF}:nop": {"reward": 1.0}})
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertNotIn("Traceback", p.stderr)
            lines = p.stdout.splitlines()
            self.assertTrue([ln for ln in lines if ln.startswith(f"{PF}: oracle: 0 trial result.json")], p.stdout)
            self.assertTrue([ln for ln in lines if ln.startswith(f"{PF}: nop:")], p.stdout)

    def test_an_unreadable_result_is_named_and_the_later_checks_still_run(self):
        """@ac(WF-97:AC-04) a truncated or non-object result.json is an error line, not a crash"""
        for corrupt in ('{"verifier_result": {"rew', "[1, 2]"):
            with self.subTest(corrupt), tempfile.TemporaryDirectory() as tmp:
                suite = make_suite(Path(tmp) / "suite")
                p = run_smoke(self, suite, {f"{PF}:oracle": {"corrupt": corrupt},
                                            f"{PF}:nop": {"reward": 1.0}})
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertNotIn("Traceback", p.stderr)
                lines = p.stdout.splitlines()
                self.assertTrue([ln for ln in lines
                                 if ln.startswith(f"{PF}: oracle: unreadable result.json")], p.stdout)
                self.assertTrue([ln for ln in lines if ln.startswith(f"{PF}: nop:")], p.stdout)

    def test_a_missing_reward_says_so(self):
        """@ac(WF-97:AC-04)"""
        with tempfile.TemporaryDirectory() as tmp:
            suite = make_suite(Path(tmp) / "suite")
            p = run_smoke(self, suite, {f"{PF}:oracle": {"reward": None}})
            self.assertIn(f"{PF}: oracle: no verifier reward", p.stdout.splitlines())

    def test_a_reused_jobs_dir_reads_only_the_new_trial(self):
        """@ac(WF-97:AC-04) a second run into the same --jobs-dir is judged on its own trials"""
        with tempfile.TemporaryDirectory() as tmp:
            suite = make_suite(Path(tmp) / "suite")
            self.assertEqual(run_smoke(self, suite, {}).returncode, 0)
            p = run_smoke(self, suite, {f"{PF}:oracle": {"reward": 0.0}})
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertTrue([ln for ln in p.stdout.splitlines()
                             if ln.startswith(f"{PF}: oracle: reward 0.0")], p.stdout)

    def test_a_hung_harbor_is_an_error_after_the_timeout(self):
        """@ac(WF-97:AC-04) run_trial's timeout branch, in process with the timeout lowered"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            suite = make_suite(tmp / "suite")
            plan = tmp / "plan.json"
            plan.write_text(json.dumps({f"{PF}:oracle": {"sleep": 30}}))
            with mock.patch.dict(os.environ, FAKE_HARBOR_PLAN=str(plan)), \
                    mock.patch.object(smoke, "TRIAL_TIMEOUT", 1):
                t = smoke.run_trial(suite / PF, "oracle", tmp / "jobs", FAKE_HARBOR)
            self.assertIsNone(t.reward)
            self.assertEqual(t.error, "harbor timed out after 1 s")

    def test_without_jobs_dir_smoke_uses_a_temporary_folder(self):
        """@ac(WF-97:AC-04) the path CI takes: no --jobs-dir"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            suite = make_suite(tmp / "suite")
            (tmp / "plan.json").write_text("{}")
            p = subprocess.run([sys.executable, str(SCRIPT), "--tasks", str(suite),
                                "--harbor", FAKE_HARBOR], capture_output=True, text=True,
                               timeout=TIMEOUT, cwd=tmp,
                               env=dict(os.environ, FAKE_HARBOR_PLAN=str(tmp / "plan.json")))
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("smoke: 1 task(s), 0 failed expectation(s)", p.stdout.splitlines())
            self.assertEqual(sorted(x.name for x in tmp.iterdir()), ["plan.json", "suite"])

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
