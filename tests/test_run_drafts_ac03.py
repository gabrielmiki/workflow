"""WF-166 AC-03: an item drafted once is no longer listed, and a second make of it is refused."""

import json
import unittest

from run_drafts_support import Case


class UsedOnce(Case):
    def setUp(self):
        super().setUp()
        self.make_record("r1", "architecture")
        self.add_item("r1", "fault", "a fault")
        self.add_item("r1", "test-idea", "idea of r1")
        self.make_record("r2", "architecture")
        self.add_item("r2", "fault", "a fault")
        self.add_item("r2", "test-idea", "idea of r2")

    def test_a_drafted_item_is_marked_used_and_refused_again(self):
        """@ac(WF-166:AC-03)"""
        first = self.make("r1", "FB-02")
        self.assertEqual(first.returncode, 0, first.stderr.decode(errors="replace"))
        self.assertEqual(json.loads((self.runs / "r1" / "used.json").read_text()), {"FB-02": "r1-FB-02"})
        self.assertEqual(self.listed(self.list_skill()), [("r2", "FB-02", "idea of r2")])
        other = self.tmp / "evals2"
        other.mkdir()
        for evals in (self.evals, other):
            with self.subTest(evals=evals.name):
                before = self.tree()
                again = self.make("r1", "FB-02", evals=evals)
                self.assertEqual(again.returncode, 2, again.stdout)
                self.assertEqual(again.stdout, b"")
                err = again.stderr.decode()
                self.assertIn("FB-02", err)
                self.assertIn("already used", err)
                self.assertEqual(self.tree(), before)

    def test_a_draft_that_fails_part_way_is_not_marked_used(self):
        """@ac(WF-166:AC-03) review F-01: a write that fails after the used.json mark takes the mark back."""
        self.add_item("r1", "test-idea", "second idea of r1")
        for label, prior in (("used.json absent", None), ("used.json present", "FB-03")):
            with self.subTest(label):
                if prior:
                    self.assertEqual(self.make("r1", prior).returncode, 0)
                before = self.tree()
                failed = self.make_failing_at("graders", "r1", "FB-02")
                self.assertEqual(failed.returncode, 2, failed.stderr.decode(errors="replace"))
                self.assertIn(b"injected", failed.stderr)
                self.assertEqual(self.tree(), before)
                self.assertIn(("r1", "FB-02", "idea of r1"), self.listed(self.list_skill()))
        retry = self.make("r1", "FB-02")
        self.assertEqual(retry.returncode, 0, retry.stderr.decode(errors="replace"))
        self.assertEqual(json.loads((self.runs / "r1" / "used.json").read_text()),
                         {"FB-02": "r1-FB-02", "FB-03": "r1-FB-03"})


if __name__ == "__main__":
    unittest.main()
