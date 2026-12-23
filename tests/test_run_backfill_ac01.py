"""WF-167 AC-01: a notes file becomes a record with its feedback and the original text."""

import unittest

from run_backfill_support import DATE, FEEDBACK, NOTES, SESSION, Case, capture_keys


class NotesImport(Case):
    def test_notes_become_a_record_with_meta_notes_and_one_feedback_item(self):
        """@ac(WF-167:AC-01)"""
        source = self.notes_file()
        printed = self.run_ok("notes", source, "--project", "pilot")
        folder = self.runs / f"{DATE}-demo-pilot"
        self.assertEqual(printed, [folder])
        self.assertEqual(self.records(), [folder.name])
        meta = self.meta(folder)
        self.assertEqual(meta, self.expected_meta(session_id=SESSION, skill="demo", project="pilot", date=DATE,
                                                  what=None, source="notes"))
        self.assertEqual(set(meta), capture_keys() | {"what", "source"}, "meta keys drifted from run_capture.py")
        self.assertEqual((folder / "notes.md").read_bytes(), NOTES.encode("utf-8"))
        self.assertEqual(self.feedback(folder), [("FB-01", "note", [], FEEDBACK.encode("utf-8"))])


if __name__ == "__main__":
    unittest.main()
