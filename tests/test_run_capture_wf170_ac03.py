"""WF-170 AC-03: the skill owner is recorded apart from the execution repository."""

import unittest

from run_capture_support import SKILL, Case, assistant, command, said


class Owner(Case):
    def setUp(self):
        super().setUp()
        self.t = self.transcript([command(SKILL), said("an answer"), assistant({"input_tokens": 1, "output_tokens": 1})])
        self.owner = self.repo_at(self.tmp / "owner" / "skills")

    def outside(self):
        return sorted(item.name for item in self.tmp.iterdir())

    def test_a_subfolder_of_the_owner_gives_its_top_level_and_the_execution_root_stays(self):
        """@ac(WF-170:AC-03)"""
        deep = self.owner / "deep" / "er"
        deep.mkdir(parents=True)
        meta = self.meta(self.capture_ok(self.t, "--skill-owner", str(deep)))
        self.assertEqual(meta.get("skill_owner_root"), str(self.owner))
        self.assertEqual(meta.get("repository_root"), str(self.project))

    def test_without_the_flag_the_owner_key_is_present_and_null(self):
        """@ac(WF-170:AC-03)"""
        meta = self.meta(self.capture_ok(self.t, runs=self.tmp / "runs-2"))
        self.assertIn("skill_owner_root", meta)
        self.assertIsNone(meta.get("skill_owner_root"))
        self.assertEqual(meta.get("repository_root"), str(self.project))

    def test_an_owner_outside_any_repository_exits_2_and_writes_nothing(self):
        """@ac(WF-170:AC-03)"""
        loose = self.tmp / "loose"
        loose.mkdir()
        before = self.outside()
        done = self.capture(self.t, "--skill-owner", str(loose))
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(str(self.t), done.stderr)
        self.assertFalse(self.runs.exists())
        self.assertEqual(self.outside(), before)


if __name__ == "__main__":
    unittest.main()
