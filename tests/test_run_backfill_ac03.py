"""WF-167 AC-03: paragraphs map to tags."""

import unittest

from run_backfill_support import Case

ROWS = (
    ("Liked: the questions were short.", "liked"),
    ("Found by the skill: a stale ADR.", "liked"),
    ("Rough spots in the second step.", "fault"),
    ("Faults seen: two retries.", "fault"),
    ("Test ideas: a run with no git.", "test-idea"),
    ("Request: a dry run.", "request"),
    ("Requested a shorter summary.", "request"),
    ("liked: lower case is not the prefix.", "note"),
    ("Anything else at all.", "note"),
)


class Tags(Case):
    def test_tag_for_each_prefix(self):
        """@ac(WF-167:AC-03)"""
        tag_for = self.load().tag_for
        for paragraph, tag in ROWS:
            with self.subTest(paragraph=paragraph):
                self.assertEqual(tag_for(paragraph), tag)

    def test_each_paragraph_is_one_item_in_order_verbatim(self):
        """@ac(WF-167:AC-03)"""
        texts = [p for p, _ in ROWS] + ["Test ideas: one\n  spread over two lines. "]
        log = "## alpha, tags (2026-03-01)\n\n" + "\n\n".join(texts) + "\n"
        [folder] = self.run_ok("log", self.log_file(log), "--project", "pilot")
        got = self.feedback(folder)
        tags = [t for _, t in ROWS] + ["test-idea"]
        self.assertEqual([(i, t, text) for i, t, _, text in got],
                         [(f"FB-{n:02d}", tag, text.encode()) for n, (tag, text) in enumerate(zip(tags, texts), 1)])


if __name__ == "__main__":
    unittest.main()
