"""WF-179 AC-03: a re-run with nothing to do leaves the stamp alone."""

import unittest

from install_stamp_support import STAMP, StampCase


class NoOpRerunKeepsStamp(StampCase):
    def check_rerun(self, *args):
        src = self.make_source()
        target = self.make_target()
        code, out = self.run_install(src, target)
        self.assertEqual(code, 0, out)
        self.assertTrue(self.stamp_path(target).is_file(), f"no {STAMP} after the install\n{out[-3000:]}")
        self.commit(target, "install")
        sentinel = self.write_sentinel(target)
        code, out = self.run_install(src, target, *args)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.stamp_path(target).read_bytes(), sentinel)
        self.assertIn("Nothing to do", out)
        self.assertNotIn("install-stamp", out)

    def test_plain_rerun(self):
        """@ac(WF-179:AC-03)"""
        self.check_rerun()

    def test_upgrade_rerun(self):
        """@ac(WF-179:AC-03)"""
        self.check_rerun("--upgrade")

    def test_skip_existing_rerun(self):
        """@ac(WF-179:AC-03)"""
        self.check_rerun("--skip-existing")


if __name__ == "__main__":
    unittest.main()
