"""WF-167 AC-04: an image that no longer exists is skipped with a warning."""

import unittest

from run_backfill_support import DATE, Case, png


class MissingImage(Case):
    def test_existing_image_is_copied_and_cited_and_the_missing_one_is_named(self):
        """@ac(WF-167:AC-04)"""
        shot = self.write("shot.png", png())
        gone = "src/gone.png"  # relative to the run's working directory, as given on the command line
        done = self.backfill("notes", self.notes_file(), "--project", "pilot", "--img", gone, "--img", shot)
        self.assertEqual(done.returncode, 0, done.stderr.decode(errors="replace"))
        self.assertIn(gone.encode(), done.stderr)
        self.assertNotIn(str(self.tmp / gone).encode(), done.stderr, "the path is not as given")
        folder = self.runs / f"{DATE}-demo-pilot"
        self.assertEqual(sorted(p.name for p in (folder / "images").iterdir()), ["FB-01-1.png"])
        self.assertEqual((folder / "images" / "FB-01-1.png").read_bytes(), png())
        [(item_id, _, cites, _)] = self.feedback(folder)
        self.assertEqual((item_id, cites), ("FB-01", [b"![FB-01-1](images/FB-01-1.png)"]))


if __name__ == "__main__":
    unittest.main()
