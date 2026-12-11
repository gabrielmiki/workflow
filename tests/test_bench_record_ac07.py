"""WF-100 AC-07: a link out of the results folder is removed, never followed.  @ac(WF-100:AC-07)"""

import os
import unittest

from bench_record_support import holding, module, tmpdir

V = "Lk8mN2bV5cX1zQ7wE4rT9yU3iO6pA0sD"


class Links(unittest.TestCase):
    def _scrub(self, results):
        mod = module(self, "scrub")
        mod.scrub(results, [V])

    def test_a_link_to_an_outside_file(self):
        outside, results = tmpdir(self), tmpdir(self, "wf100-results-")
        target = outside / "creds.txt"
        target.write_text(f"token {V}\n")
        before = target.read_bytes()
        os.symlink(target, results / "link.txt")
        self._scrub(results)
        self.assertFalse(os.path.lexists(results / "link.txt"))
        self.assertEqual(target.read_bytes(), before)

    def test_a_link_to_an_outside_folder(self):
        outside, results = tmpdir(self), tmpdir(self, "wf100-results-")
        (outside / "d").mkdir()
        target = outside / "d" / "creds.txt"
        target.write_text(f"token {V}\n")
        before = target.read_bytes()
        os.symlink(outside / "d", results / "linkdir")
        self._scrub(results)
        self.assertFalse(os.path.lexists(results / "linkdir"))
        self.assertEqual(target.read_bytes(), before)

    def test_a_link_to_an_inside_file(self):
        results = tmpdir(self, "wf100-results-")
        target = results / "real.txt"
        target.write_text(f"token {V}\n")
        os.symlink(target, results / "link.txt")
        self._scrub(results)
        self.assertFalse(os.path.lexists(results / "link.txt"))
        self.assertEqual(holding(results, V), [])
        self.assertTrue(target.is_file())


if __name__ == "__main__":
    unittest.main()
