"""WF-163 AC-06: meta.json says which skill version ran (outside a repository is refused: WF-170 AC-01)."""

import unittest

from run_capture_support import SKILL, Case, assistant, command, expected_skill_hash, git, said, set_back


class Stamp(Case):
    def setUp(self):
        super().setUp()
        self.t = self.transcript([command(SKILL), said("an answer"), assistant({"input_tokens": 1, "output_tokens": 1})])

    def stamp(self, runs_name: str = "runs") -> dict:
        """The meta.json of a capture into ``<scratch>/<runs_name>``: a session is captured once per runs dir."""
        return self.meta(self.capture_ok(self.t, runs=self.tmp / runs_name))

    def test_a_committed_skill_gives_the_head_and_not_dirty(self):
        """@ac(WF-163:AC-06)"""
        meta = self.stamp()
        self.assertEqual(meta["commit"], self.first_commit)
        self.assertIs(meta["dirty"], False)
        self.assertEqual(meta["skill_hash"], expected_skill_hash(self.skill_dir))

    def test_an_edited_skill_file_is_dirty_and_changes_the_hash(self):
        """@ac(WF-163:AC-06)"""
        clean = self.stamp()["skill_hash"]
        (self.skill_dir / "SKILL.md").write_text("# edited\n")
        set_back(self.skill_dir)
        meta = self.stamp("runs-2")
        self.assertIs(meta["dirty"], True)
        self.assertNotEqual(meta["skill_hash"], clean)
        self.assertEqual(meta["skill_hash"], expected_skill_hash(self.skill_dir))

    def test_an_untracked_file_in_the_skill_folder_is_dirty(self):
        """@ac(WF-163:AC-06)"""
        (self.skill_dir / "new.md").write_text("new\n")
        set_back(self.skill_dir)
        self.assertIs(self.stamp()["dirty"], True)

    def test_the_hash_is_the_same_on_two_runs_of_the_same_files(self):
        """@ac(WF-163:AC-06)"""
        self.assertEqual(self.stamp()["skill_hash"], self.stamp("runs-2")["skill_hash"])

    def test_a_git_that_does_not_answer_in_time_exits_2_and_writes_nothing(self):
        """@ac(WF-163:AC-06)"""
        hook = self.tmp / "slow.sh"
        hook.write_text("#!/bin/sh\nsleep 30\n")
        hook.chmod(0o755)
        git(self.project, "config", "core.fsmonitor", str(hook), env=self.env)
        done = self.capture(self.t, "--git-timeout", "1")
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(str(self.t), done.stderr)
        self.assertFalse(self.runs.exists())


if __name__ == "__main__":
    unittest.main()
