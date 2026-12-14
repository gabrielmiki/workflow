"""WF-104 AC-06: no hidden path reaches the agent, in the bare container or with the harness installed."""

import unittest

from bench_harness_support import STEPS, RecordingEnv, run_steps
from bench_smoke_support import make_suite, run_smoke, smoke
from bench_tasks_support import SCOPE, real_trial, task, temp

T = "t1"
CLEAN = ["/", "/app", "/app/wordfreq.py"]
CHECKS = {"hidden": (f"{T}:{smoke.LIST_AGENT}", {}), "harness": (f"{T}:{smoke.HARNESS_AGENT}", {"reward": 1.0})}
LEAKS = ["/tests", "/tests/x", "/solution", "/solution/solve.sh", "/app/human.toml", "/app/task.toml", "/app/solve.sh",
         "/app/test_wordfreq_hidden.py", "/opt/harness-src/bench", "/opt/harness-src/bench/smoke.py", "/opt/bench/record.py"]
ORDINARY = ["/opt/bench", "/opt/bench/fake_reviewer.py", "/opt/bench/harness.toml", "/usr/share/doc/test.sh",
            "/opt/harness-src/template/x", "/opt/benchmark/x", "/testsuite/a", "/solutions/a", "/opt/harness-src/bench.md"]


class SmokeJudgesBothListings(unittest.TestCase):
    def smoke(self, check, **outcome):
        key, base = CHECKS[check]
        p = run_smoke(self, make_suite(temp(self) / "suite", (T,)), {key: {**base, **outcome}})
        self.assertNotIn("Traceback", p.stderr)
        return p.returncode, [ln for ln in p.stdout.splitlines() if ln.startswith(f"{T}: ")]

    def test_a_hidden_path_fails_the_check_that_saw_it(self):
        """@ac(WF-104:AC-06)"""
        for check in CHECKS:
            for path in LEAKS:
                with self.subTest(check=check, path=path):
                    code, lines = self.smoke(check, files=CLEAN + [path])
                    self.assertEqual((code, len(lines)), (1, 1), lines)
                    self.assertTrue(lines[0].startswith(f"{T}: {check}: "), lines)
                    self.assertTrue(lines[0].endswith(f" {path}"), lines)

    def test_a_failed_trial_still_names_what_it_showed(self):
        """@ac(WF-104:AC-06)  Review F-01: the trial's own failure does not hide a leak."""
        for check, why, outcome in (("harness", "reward 0.0", {"reward": 0.0}),
                                    ("harness", "harness_tree", {"harness": {"harness_tree": "0" * 40}}),
                                    ("harness", "preflight_exit", {"harness": {"preflight_exit": 1}}),
                                    ("harness", "boom", {"exception": "boom"}), ("hidden", "boom", {"exception": "boom"})):
            with self.subTest(check=check, why=why):
                code, lines = self.smoke(check, **outcome, files=CLEAN + ["/tests/x"])
                self.assertEqual((code, len(lines)), (1, 2), lines)
                self.assertIn(why, lines[0])
                self.assertEqual(lines[1], f"{T}: {check}: the agent can see /tests/x")
                _, lines = self.smoke(check, **outcome, files=None)  # no listing says nothing more
                self.assertEqual(len(lines), 1, lines)

    def test_an_ordinary_path_does_not(self):
        """@ac(WF-104:AC-06)"""
        for check in CHECKS:
            with self.subTest(check):
                self.assertEqual(self.smoke(check, files=CLEAN + ORDINARY), (0, []))

    def test_the_harness_trial_must_show_a_real_listing(self):
        """@ac(WF-104:AC-06)"""
        for name, files, has in (("none", None, "files.txt"), ("without the control", ["/", "/app"], "/app/wordfreq.py")):
            with self.subTest(name):
                code, lines = self.smoke("harness", files=files)
                self.assertEqual((code, len(lines)), (1, 1), lines)
                self.assertTrue(lines[0].startswith(f"{T}: harness: "), lines)
                self.assertIn(has, lines[0])


class TheTrialListsItsContainer(unittest.TestCase):
    def test_the_listing_comes_after_the_preflight_and_before_the_solution(self):
        """@ac(WF-104:AC-06)"""
        env = RecordingEnv([(STEPS["list"], 0, "/\n/app/wordfreq.py\n")])
        logs, err = run_steps(self, env)
        self.assertIsNone(err)
        at = [i for i, c in enumerate(env.calls) if c[0] == "exec" and STEPS["list"] in c[1]]
        self.assertEqual(len(at), 1)
        (preflight,) = [i for i, c in enumerate(env.calls) if c[0] == "exec" and STEPS["preflight"] in c[1]]
        (solution,) = [i for i, c in enumerate(env.calls) if c[0] == "upload_dir" and c[1] == "/solution"]
        self.assertTrue(preflight < at[0] < solution, (preflight, at, solution))
        self.assertEqual((logs / "files.txt").read_text(), "/\n/app/wordfreq.py\n")

    def test_a_failed_listing_ends_the_trial_without_a_solution(self):
        """@ac(WF-104:AC-06)"""
        env = RecordingEnv([(STEPS["list"], 1, "/app\n")])
        logs, err = run_steps(self, env)
        self.assertIn("list: exit 1", str(err))
        self.assertFalse([c for c in env.uploads() if c[1].startswith("/solution")])
        self.assertFalse((logs / "files.txt").exists())

    def test_a_model_trial_lists_nothing(self):
        """@ac(WF-104:AC-06)  A model trial runs what it ran before."""
        self.assertIn("list", STEPS)
        env = RecordingEnv()
        logs, err = run_steps(self, env, mode="model", model="claude-sonnet-5-5")
        self.assertIsNone(err)
        self.assertFalse([c for c in env.execs() if STEPS["list"] in c[1]])
        self.assertFalse((logs / "files.txt").exists())


class RealTrial(unittest.TestCase):
    def test_the_installed_container_shows_the_project_and_nothing_hidden(self):
        """@ac(WF-104:AC-06)"""
        folder = task(self, SCOPE)
        t = real_trial(self, folder, smoke.HARNESS_AGENT,
                       kwargs={"ref": "HEAD", "mode": "no-model", "task_dir": str(folder)})
        listing = t.trial_dir / "agent" / "files.txt"
        self.assertTrue(listing.is_file(), "the harness trial wrote no listing")
        paths = listing.read_text().splitlines()
        for path in ("/app/stock.py", "/opt/harness-src/install.py", "/opt/bench/harness.toml", "/etc/passwd"):
            self.assertIn(path, paths)
        self.assertEqual(smoke.hidden_paths(folder, paths), [])


if __name__ == "__main__":
    unittest.main()
