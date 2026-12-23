"""WF-167 AC-07: a run with no feedback text gets a record and no feedback.md."""

import unittest

from run_backfill_support import DATE, NOTES, Case

EMPTY = NOTES[:NOTES.index("## 0.")] + "## 0. My feedback on the run\n\n\n" + NOTES[NOTES.index("## 1."):]
ABSENT = NOTES[:NOTES.index("## 0.")] + NOTES[NOTES.index("## 1."):]
# alpha holds only a whitespace line; gamma has no line at all before the next heading.
LOG = ("## alpha, quiet (2026-03-01)\n\n  \n\n## gamma, silent (2026-03-03)\n"
       "## beta, said something (2026-03-02)\n\nNoted it.\n")


class NoFeedback(Case):
    def test_notes_with_an_empty_or_absent_feedback_section(self):
        """@ac(WF-167:AC-07)"""
        for label, text in (("empty", EMPTY), ("absent", ABSENT)):
            with self.subTest(section=label):
                for path in sorted(self.runs.rglob("*"), reverse=True):
                    path.rmdir() if path.is_dir() else path.unlink()
                source = self.notes_file(text)
                [folder] = self.run_ok("notes", source, "--project", "pilot")
                self.assertEqual(folder, self.runs / f"{DATE}-demo-pilot")
                self.assertEqual(sorted(p.name for p in folder.iterdir()), ["meta.json", "notes.md"])
                self.assertEqual((folder / "notes.md").read_bytes(), text.encode())

    def test_a_log_section_with_no_paragraph(self):
        """@ac(WF-167:AC-07)"""
        quiet, silent, said = self.run_ok("log", self.log_file(LOG), "--project", "pilot")
        for folder in (quiet, silent):
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ["meta.json"], folder.name)
        self.assertEqual(self.feedback(said), [("FB-01", "note", [], b"Noted it.")])


if __name__ == "__main__":
    unittest.main()
