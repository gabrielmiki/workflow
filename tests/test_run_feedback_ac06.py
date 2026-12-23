"""WF-165 AC-06: a failed copy leaves nothing, and a crash leaves a state the next save repairs."""

import contextlib
import errno
import io
import unittest
from unittest import mock

from run_feedback_support import Case, item, items, load_script, png


class Recovery(Case):
    def test_a_failed_second_copy_removes_the_first_and_keeps_the_obstacle(self):
        """@ac(WF-165:AC-06)"""
        (self.record / "feedback.md").write_bytes(b"")
        obstacle = self.record / "images" / "FB-01-2.png"
        obstacle.mkdir(parents=True)
        (obstacle / "inside").write_bytes(b"x")
        done = self.save("two", images=[self.source("p1.png", png(1)), self.source("p2.png", png(2))])
        self.assertEqual(done.returncode, 2, done.stderr.decode(errors="replace"))
        err = done.stderr.decode(errors="replace")
        # Named as the copy that failed, not as an orphan the save tried to delete
        self.assertIn("copy p2.png to images/FB-01-2.png", err)
        self.assertNotIn("Errno", err)
        self.assertEqual(done.stdout, b"")
        self.assertEqual(self.feedback(), b"")
        self.assertFalse((self.record / "images" / "FB-01-1.png").exists(), "the first copy was left behind")
        self.assertTrue(obstacle.is_dir())
        self.assertEqual((obstacle / "inside").read_bytes(), b"x")

    def test_orphans_of_a_crashed_save_are_replaced_and_other_files_kept(self):
        """@ac(WF-165:AC-06)"""
        (self.record / "feedback.md").write_bytes(b"")
        images = self.record / "images"
        images.mkdir()
        (images / "FB-01-1.png").write_bytes(b"old one")
        (images / "FB-01-3.png").write_bytes(b"old three")
        (images / "keep.txt").write_bytes(b"keep")
        (images / "FB-01-2.png").mkdir()  # named like an orphan, but a folder: left alone
        new = png(9)
        receipt = self.save_ok("after the crash", images=[self.source("n.png", new)])
        self.assertEqual(receipt["item_id"], "FB-01")
        self.assertEqual((images / "FB-01-1.png").read_bytes(), new)
        self.assertFalse((images / "FB-01-3.png").exists(), "an orphan of the crashed save is still there")
        self.assertEqual((images / "keep.txt").read_bytes(), b"keep")
        self.assertTrue((images / "FB-01-2.png").is_dir(), "a folder named like an orphan was removed")
        self.assertEqual([i for i, _, _, _ in items(self.feedback())], ["FB-01"])

    def test_orphan_removal_leaves_the_images_of_earlier_items(self):
        """@ac(WF-165:AC-06)"""
        first = png(1)
        self.assertEqual(self.save_ok("one", images=[self.source("a.png", first)])["item_id"], "FB-01")
        self.assertEqual(self.save_ok("two", images=[self.source("b.png", png(2))])["item_id"], "FB-02")
        images = self.record / "images"
        self.assertTrue((images / "FB-01-1.png").is_file(), "an earlier item's image was removed")
        self.assertEqual((images / "FB-01-1.png").read_bytes(), first)
        self.assertEqual(sorted(p.name for p in images.iterdir()), ["FB-01-1.png", "FB-02-1.png"])

    def test_a_failed_append_takes_back_the_item_and_its_images(self):
        """@ac(WF-165:AC-06)"""
        before = item("FB-01", "liked", "2026-01-01", [], b"already here")
        (self.record / "feedback.md").write_bytes(before)
        script = load_script()
        full = OSError(errno.ENOSPC, "No space left on device")
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(script.os, "fsync", side_effect=full), contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            rc = script.main(self.argv("two", images=[self.source("a.png", png(1))]))
        self.assertEqual(rc, 2, stderr.getvalue())
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(self.feedback(), before, "the item of a failed save is still in feedback.md")
        self.assertFalse((self.record / "images").exists(), "the images of a failed save are still there")


if __name__ == "__main__":
    unittest.main()
