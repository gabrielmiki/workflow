import unittest

import support  # noqa: F401  (puts bin/ on the path)

from core.rules import receipt

PUBLISHED = {"outcome": "published", "pr": 7, "reviewed_sha": "a" * 40, "findings": []}
DISPOSED = {**PUBLISHED, "dispositions": [], "final_head": "b" * 40, "disposed_head": "b" * 40}


class Phase(unittest.TestCase):
    """The step is worked out from the keys (ADR-0002), so every receipt ever written reads the same."""

    def test_each_step(self):
        cases = {
            receipt.NONE: {},
            receipt.PENDING: {"outcome": "pending", "pr": 7},
            receipt.BLOCKED: {"outcome": "blocked", "pr": 7, "reason": "head moved"},
            receipt.PUBLISHED: PUBLISHED,
            receipt.DISPOSED: DISPOSED,
            receipt.FINAL: {**DISPOSED, "final_at": "2026-11-27T10:00:00+00:00"},
            receipt.MERGED: {**DISPOSED, "final_at": "t", "merge_commit": "c" * 40, "merged_verified_at": "t"},
        }
        for step, rec in cases.items():
            with self.subTest(step):
                self.assertEqual(receipt.phase(rec), step)

    def test_reached_follows_the_published_line(self):
        final = {**DISPOSED, "final_at": "t"}
        self.assertTrue(receipt.reached(final, receipt.PUBLISHED))
        self.assertTrue(receipt.reached(final, receipt.DISPOSED))
        self.assertFalse(receipt.reached(final, receipt.MERGED))
        for off_line in ({}, {"outcome": "pending"}, {"outcome": "blocked"}):
            self.assertFalse(receipt.reached(off_line, receipt.PUBLISHED))

    def test_of_reads_the_state(self):
        self.assertEqual(receipt.of(None), {})
        self.assertEqual(receipt.of({"review": PUBLISHED}), PUBLISHED)


class Heads(unittest.TestCase):
    def test_a_later_dispose_keeps_the_first_head(self):
        self.assertEqual(receipt.first_dispose_head(PUBLISHED, "h1"), "h1")
        self.assertEqual(receipt.first_dispose_head(DISPOSED, "h2"), "b" * 40)

    def test_final_compares_with_the_dispose_head_or_an_older_final_head(self):
        self.assertEqual(receipt.final_baseline(DISPOSED), "b" * 40)
        older = {k: v for k, v in DISPOSED.items() if k != "disposed_head"}
        self.assertEqual(receipt.final_baseline(older), "b" * 40)

    def test_a_dispose_reopens_a_final_receipt(self):
        final = {**DISPOSED, "final_at": "t"}
        self.assertEqual(receipt.phase(receipt.reopened(final)), receipt.DISPOSED)
        self.assertEqual(final["final_at"], "t")  # the caller's receipt is not changed

    def test_merge_head(self):
        self.assertEqual(receipt.merge_head(PUBLISHED), "a" * 40)
        self.assertEqual(receipt.merge_head(DISPOSED), "b" * 40)


class DispositionKey(unittest.TestCase):
    def test_first_same_and_changed(self):
        first = [{"id": "F-01", "disposition": "escalated"}]
        self.assertEqual(receipt.disposition_key(PUBLISHED, first), "dispositions")
        recorded = {**PUBLISHED, "dispositions": first, "disposition_key": "dispositions"}
        self.assertEqual(receipt.disposition_key(recorded, first), "dispositions")
        changed = receipt.disposition_key(recorded, [{"id": "F-01", "disposition": "fixed"}])
        self.assertRegex(changed, r"^dispositions-[0-9a-f]{12}$")


if __name__ == "__main__":
    unittest.main()


class Moves(unittest.TestCase):
    """Only the moves write the step keys, so a walk through them is the whole line."""

    def test_a_review_walks_pending_to_merged(self):
        rec = receipt.pending({"pr": 7, "reviewed_sha": "a" * 40, "findings": []}, "t0")
        self.assertEqual(receipt.phase(rec), receipt.PENDING)
        steps = [
            (lambda r: receipt.published(r, 11, {"F-1": 3}, "t1"), receipt.PUBLISHED),
            (lambda r: receipt.disposed(r, [], "b" * 40, 12, []), receipt.DISPOSED),
            (lambda r: receipt.final(r, "b" * 40, "t2"), receipt.FINAL),
            (lambda r: receipt.merged(r, "c" * 40, "t3"), receipt.MERGED),
        ]
        for move, step in steps:
            with self.subTest(step):
                rec = move(rec)
                self.assertEqual(receipt.phase(rec), step)
        self.assertEqual(receipt.merge_head(rec), "b" * 40)

    def test_a_dispose_after_final_reopens_and_keeps_the_first_head(self):
        first = receipt.disposed(PUBLISHED, [{"id": "F-1"}], "b" * 40, 12, ["F-1"])
        final = receipt.final(first, "b" * 40, "t")
        again = receipt.disposed(final, [{"id": "F-1", "x": 1}], "d" * 40, 13, [])
        self.assertEqual(receipt.phase(again), receipt.DISPOSED)
        self.assertEqual((again["disposed_head"], again["final_head"]), ("b" * 40, "d" * 40))
        self.assertNotEqual(again["disposition_key"], first["disposition_key"])

    def test_blocked_replaces_the_receipt(self):
        rec = receipt.blocked(7, "a" * 40, "head moved", "t")
        self.assertEqual(receipt.phase(rec), receipt.BLOCKED)
        self.assertFalse(receipt.reached(rec, receipt.PUBLISHED))
