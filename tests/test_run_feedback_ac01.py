"""WF-165 AC-01: a text item keeps the author's words exactly and the receipt says where it went."""

import json
import unittest

from run_feedback_support import Case, item, utc_today

TEXT = "-- keep   this\n\n  as written  "


class ExactText(Case):
    def test_text_is_saved_byte_for_byte_and_the_receipt_is_the_only_output(self):
        """@ac(WF-165:AC-01)"""
        before = utc_today()
        done = self.save(TEXT)
        after = utc_today()
        self.assertEqual(done.returncode, 0, done.stderr.decode(errors="replace"))
        self.assertEqual(done.stderr, b"")
        self.assertEqual(json.loads(done.stdout), {"item_id": "FB-01", "tag": "note",
                                                   "run_folder": str(self.record), "images": []})
        self.assertEqual(done.stdout.strip().count(b"\n"), 0, "stdout holds more than the receipt")
        expected = {item("FB-01", "note", day, [], TEXT.encode()) for day in (before, after)}
        self.assertIn(self.feedback(), expected)


if __name__ == "__main__":
    unittest.main()
