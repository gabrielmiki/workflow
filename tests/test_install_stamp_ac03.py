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

    def test_rerun_that_only_restores_the_gitignore_block_writes_the_stamp(self):
        """@ac(WF-179:AC-03)"""
        src = self.make_source()
        target = self.make_target()
        code, out = self.run_install(src, target)
        self.assertEqual(code, 0, out)
        (target / ".gitignore").unlink()
        self.commit(target, "install, without the .gitignore block")
        sentinel = self.write_sentinel(target)
        code, out = self.run_install(src, target)
        self.assertEqual(code, 0, out)
        self.assertIn("  update .gitignore (harness block)", out.splitlines())
        self.assertIn(f"  update {STAMP}", out.splitlines())
        self.assertNotEqual(self.stamp_path(target).read_bytes(), sentinel)
        self.assertEqual(self.read_stamp(target, out)["mode"], "install")


if __name__ == "__main__":
    unittest.main()
