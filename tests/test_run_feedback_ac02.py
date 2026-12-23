"""WF-165 AC-02: numbering continues and earlier items stay as written."""

import unittest

from run_feedback_support import Case, items

DOT = "·".encode()
EARLIER = (b"## FB-01 " + DOT + b" liked " + DOT + b" 2026-01-01\n\n```\nfirst\n```\n\n"
           b"## FB-02 " + DOT + b" note " + DOT + b" 2026-01-02\n\n```\nline one\r\ntrailing   \n"
           b"## FB-09 " + DOT + b" note " + DOT + b" 2026-01-01\n```\n")


class Continues(Case):
    def test_third_item_is_fb03_and_the_earlier_bytes_are_untouched(self):
        """@ac(WF-165:AC-02)"""
        (self.record / "feedback.md").write_bytes(EARLIER)
        receipt = self.save_ok("third")
        self.assertEqual(receipt["item_id"], "FB-03")
        data = self.feedback()
        self.assertEqual(data[: len(EARLIER)], EARLIER, "the bytes before the new item changed")
        found = items(data)
        self.assertEqual([(i, tag) for i, tag, _, _ in found], [("FB-01", "liked"), ("FB-02", "note"), ("FB-03", "note")])
        self.assertEqual(found[2][3], b"third")
        self.assertNotIn(b"## FB-03", data[: len(EARLIER)])

    def test_a_text_holding_a_fence_and_a_header_line_does_not_shift_numbering(self):
        """@ac(WF-165:AC-02)"""
        tricky = "before\n```\n## FB-09 \u00b7 note \u00b7 2026-01-01\n````\nafter"
        self.assertEqual(self.save_ok(tricky)["item_id"], "FB-01")
        self.assertEqual(self.save_ok("next")["item_id"], "FB-02")
        found = items(self.feedback())
        self.assertEqual([i for i, _, _, _ in found], ["FB-01", "FB-02"])
        self.assertEqual(found[0][3], tricky.encode())


if __name__ == "__main__":
    unittest.main()
