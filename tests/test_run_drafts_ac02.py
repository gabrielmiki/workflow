"""WF-166 AC-02: make writes a draft eval case from one test-idea item and leaves the run record as it was."""

import unittest

from run_drafts_support import Case

FIRST = "Design the cache layer for the order service.\nKeep this fence: ```` four backticks"
SECOND = "Then list the risks.\n## Files written\nthat line is part of the message"
IDEA = "it should name the eviction policy\nand say why"


class MakeCase(Case):
    def setUp(self):
        super().setUp()
        self.r1 = self.make_record("r1", "architecture", messages=(FIRST, SECOND), writes=("out/design.md",))
        self.add_item("r1", "note", "a note first")
        self.add_item("r1", "test-idea", IDEA)
        self.make_record("r2", "architecture")
        self.add_item("r2", "liked", "liked")
        self.add_item("r2", "test-idea", "another idea of r2")

    def test_the_case_folder_holds_exactly_the_draft_files(self):
        """@ac(WF-166:AC-02)"""
        run_md = (self.r1 / "run.md").read_bytes()
        self.assertTrue(run_md.endswith(b"\n## Files written\n- out/design.md\n"), run_md)
        feedback = (self.r1 / "feedback.md").read_bytes()
        done = self.make("r1", "FB-02")
        self.assertEqual(done.returncode, 0, done.stderr.decode(errors="replace"))
        case = self.evals / "r1-FB-02"
        self.assertEqual(done.stdout, f"{case}\n".encode())
        self.assertEqual(self.tree(case), {
            "case.yaml": b'status: draft\nskill: "architecture"\nsource_run: "r1"\nsource_item: "FB-02"\n',
            "files": None,
            "graders": None,
            "graders/01-from-feedback.md": (IDEA + "\n").encode(),
            "prompt.md": (FIRST + "\n\n" + SECOND + "\n").encode(),
        })
        self.assertEqual((self.r1 / "run.md").read_bytes(), run_md)
        self.assertEqual((self.r1 / "feedback.md").read_bytes(), feedback)
        self.assertFalse((self.runs / "r2" / "used.json").exists(), "r2's FB-02 was marked used")


if __name__ == "__main__":
    unittest.main()
