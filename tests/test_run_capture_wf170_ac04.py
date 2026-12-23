"""WF-170 AC-04: a session with more than one skill call is refused."""

import unittest

from run_capture_support import SKILL, Case, command, said, set_back, skill_folder

ROWS = {
    1: (("model", SKILL, SKILL), "project-vision, project-vision"),
    2: ((SKILL, "second-skill"), "project-vision, second-skill"),
    3: ((SKILL, "model", "clear"), None),
    4: ((SKILL, "no-such-skill"), None),
}


class OneCall(Case):
    def setUp(self):
        super().setUp()
        set_back(skill_folder(self.project, "second-skill"))

    def outside(self):
        return sorted(item.name for item in self.tmp.iterdir())

    def test_each_row_gives_its_expected_result(self):
        """@ac(WF-170:AC-04)"""
        for row, (names, refused) in ROWS.items():
            with self.subTest(row=row):
                t = self.transcript([*(command(name) for name in names), said("an answer")], f"row{row}.jsonl")
                runs = self.tmp / f"runs-{row}"
                if refused is None:
                    self.assertEqual(self.meta(self.capture_ok(t, runs=runs))["skill"], SKILL)
                    continue
                before = self.outside()
                done = self.capture(t, runs=runs)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn(str(t), done.stderr)
                self.assertIn(refused, done.stderr)
                self.assertFalse(runs.exists())
                self.assertEqual(self.outside(), before)


if __name__ == "__main__":
    unittest.main()
