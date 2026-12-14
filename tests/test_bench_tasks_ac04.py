"""WF-104 AC-04: the harness agent runs both tasks in no-model mode, and every task has what a trial needs."""

import tomllib
import unittest

from bench_tasks_support import BUG, PLAIN, SCOPE, TASKS, real_trial, smoke, task  # first: it makes `bench` importable

from bench import harness_trial, simulated_human


class RealTrials(unittest.TestCase):
    def test_the_harness_agent_reaches_reward_1_on_both(self):
        """@ac(WF-104:AC-04)"""
        for name in (BUG, SCOPE):
            with self.subTest(name):
                folder = task(self, name)
                t = real_trial(self, folder, smoke.HARNESS_AGENT,
                               kwargs={"ref": "HEAD", "mode": "no-model", "task_dir": str(folder)})
                self.assertEqual(t.reward, 1.0)


class EveryTask(unittest.TestCase):
    def suite(self):
        found = smoke.tasks(TASKS)
        self.assertLessEqual({BUG, PLAIN, SCOPE}, {t.name for t in found})
        return found

    def test_the_settings_are_plain_features(self):
        """@ac(WF-104:AC-04)  A task with a running app (WF-105) adds its [runtime], and its probe to the allowed commands."""
        want = tomllib.loads((TASKS / PLAIN / "harness.toml").read_text())
        for folder in self.suite():
            with self.subTest(folder.name):
                got = tomllib.loads((folder / "harness.toml").read_text())
                if "runtime" in got:
                    got["permissions"]["allow"].remove(got.pop("runtime")["probe"])
                self.assertEqual(got, want)

    def test_the_image_is_plain_features(self):
        """@ac(WF-104:AC-04)"""
        want = (TASKS / PLAIN / "environment" / "Dockerfile").read_bytes()
        for folder in self.suite():
            with self.subTest(folder.name):
                self.assertEqual((folder / "environment" / "Dockerfile").read_bytes(), want)

    def test_the_simulated_human_can_answer(self):
        """@ac(WF-104:AC-04)"""
        pause = {"detail": {"class": "routing", "question": "Confirm the follow-up routing?"}}
        for folder in self.suite():
            with self.subTest(folder.name):
                script = simulated_human.load_script(folder / "human.toml")
                self.assertEqual(simulated_human.match(pause, script), ("script", "follow-ups", "A: confirm as routed"))

    def test_the_instruction_makes_a_ticket(self):
        """@ac(WF-104:AC-04)"""
        for folder in self.suite():
            with self.subTest(folder.name):
                instruction = (folder / "instruction.md").read_text()
                self.assertIn(instruction.rstrip("\n"), harness_trial.ticket_text(instruction))

    def test_the_canary_is_in_every_file_but_the_projects(self):
        """@ac(WF-104:AC-04)"""
        canary = (TASKS / "CANARY").read_text().strip()
        for folder in self.suite():
            with self.subTest(folder.name):
                repo = folder / "environment" / "repo"
                files = [p for p in sorted(folder.rglob("*")) if p.is_file() and "__pycache__" not in p.parts]
                wrong = [str(p.relative_to(folder)) for p in files
                         if (canary in p.read_text()) == p.is_relative_to(repo)]
                self.assertEqual(wrong, [])


if __name__ == "__main__":
    unittest.main()
