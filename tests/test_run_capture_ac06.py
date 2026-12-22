"""WF-163 AC-06: meta.json says which skill version ran."""

import unittest

from run_capture_support import SKILL, Case, assistant, command, expected_skill_hash, said


class Stamp(Case):
    def setUp(self):
        super().setUp()
        self.t = self.transcript([command(SKILL), said("an answer"), assistant({"input_tokens": 1, "output_tokens": 1})])

    def stamp(self) -> dict:
        return self.meta(self.capture_ok(self.t))

    def test_a_committed_skill_gives_the_head_and_not_dirty(self):
        """@ac(WF-163:AC-06)"""
        head = self.init_repo(self.project)
        meta = self.stamp()
        self.assertEqual(meta["commit"], head)
        self.assertIs(meta["dirty"], False)
        self.assertEqual(meta["skill_hash"], expected_skill_hash(self.skill_dir))

    def test_an_edited_skill_file_is_dirty_and_changes_the_hash(self):
        """@ac(WF-163:AC-06)"""
        self.init_repo(self.project)
        clean = self.stamp()["skill_hash"]
        (self.skill_dir / "SKILL.md").write_text("# edited\n")
        meta = self.stamp()
        self.assertIs(meta["dirty"], True)
        self.assertNotEqual(meta["skill_hash"], clean)
        self.assertEqual(meta["skill_hash"], expected_skill_hash(self.skill_dir))

    def test_an_untracked_file_in_the_skill_folder_is_dirty(self):
        """@ac(WF-163:AC-06)"""
        self.init_repo(self.project)
        (self.skill_dir / "new.md").write_text("new\n")
        self.assertIs(self.stamp()["dirty"], True)

    def test_the_hash_is_the_same_on_two_runs_of_the_same_files(self):
        """@ac(WF-163:AC-06)"""
        self.init_repo(self.project)
        self.assertEqual(self.stamp()["skill_hash"], self.stamp()["skill_hash"])

    def test_outside_a_repository_commit_and_dirty_are_null_and_the_hash_is_set(self):
        """@ac(WF-163:AC-06)"""
        meta = self.stamp()
        self.assertIn("commit", meta)
        self.assertIsNone(meta["commit"])
        self.assertIn("dirty", meta)
        self.assertIsNone(meta["dirty"])
        self.assertEqual(meta["skill_hash"], expected_skill_hash(self.skill_dir))


if __name__ == "__main__":
    unittest.main()
