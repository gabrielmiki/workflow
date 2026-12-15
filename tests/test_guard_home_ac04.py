"""WF-124 AC-04: what the guard decides does not change."""

import unittest

from guard_home_support import HomeCase


class SameDecision(HomeCase):
    repo_under_home = True

    def test_outside_and_inside_refusals_are_unchanged(self):
        """@ac(WF-124:AC-04)"""
        self.set_amendments(1)
        code, err, _, line = self.refuse(f"{self.h}/notes.md", tool="Edit")
        self.assertEqual(code, 2)
        self.assertIn(f"'{self.h}/notes.md' resolves outside the repository", err)
        d = line["detail"]
        self.assertEqual((d["reason"], d["tool"], d["amendments_used"]), ("outside_repo", "Edit", 1))

        code, err, _, line = self.refuse("/etc/hosts")
        self.assertEqual(code, 2)
        self.assertIn("'/etc/hosts' resolves outside", err)
        self.assertEqual((line["detail"]["path"], line["detail"]["reason"]), ("/etc/hosts", "outside_repo"))

        code, _, _, line = self.refuse("src/other/x.py")
        self.assertEqual(code, 2)
        self.assertEqual((line["detail"]["path"], line["detail"]["reason"]), ("src/other/x.py", "out_of_scope"))


if __name__ == "__main__":
    unittest.main()
