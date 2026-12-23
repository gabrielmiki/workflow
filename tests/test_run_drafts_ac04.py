"""WF-166 AC-04: an item that is not an unused test idea of the skill is refused, and nothing is written."""

import json
import unittest

from run_drafts_support import Case


class Refusals(Case):
    def setUp(self):
        super().setUp()
        self.make_record("r1", "architecture")
        self.add_item("r1", "fault", "a fault")             # FB-01
        self.add_item("r1", "test-idea", "idea two")        # FB-02
        self.add_item("r1", "liked", "liked it")            # FB-03
        self.add_item("r1", "test-idea", "idea four")       # FB-04, already drafted
        (self.runs / "r1" / "used.json").write_text(json.dumps({"FB-04": "r1-FB-04"}))
        self.make_record("o1", "other")
        self.add_item("o1", "test-idea", "idea of another skill")

    def test_each_refusal_exits_2_with_one_line_and_writes_nothing(self):
        """@ac(WF-166:AC-04)"""
        rows = [
            ("r1", "FB-01", "FB-01", "its tag fault"),
            ("r1", "FB-03", "FB-03", "its tag liked"),
            ("r1", "FB-09", "FB-09", "not found"),
            ("o1", "FB-01", "o1", "its skill other"),
            ("r1", "FB-02", "r1-FB-02", "already exists"),
            ("r1", "FB-02/../x", "FB-02/../x", "not an item id (FB-NN)"),
            ("../r1", "FB-02", "../r1", "not one folder name"),
        ]
        for run, item, value, reason in rows:
            with self.subTest(reason=reason):
                existing = self.evals / "r1-FB-02"
                if reason == "already exists":
                    existing.mkdir()
                before = self.tree()
                done = self.make(run, item)
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertEqual(done.stdout, b"")
                err = done.stderr.decode()
                self.assertEqual(err.count("\n"), 1, err)
                self.assertTrue(err.endswith("\n"), err)
                self.assertIn(value, err)
                self.assertIn(reason, err)
                self.assertEqual(self.tree(), before)
                if existing.exists():
                    existing.rmdir()


if __name__ == "__main__":
    unittest.main()
