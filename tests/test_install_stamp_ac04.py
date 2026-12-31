"""WF-179 AC-04: a dry run says it would write the stamp, and writes nothing."""

import unittest

from install_stamp_support import STAMP, StampCase


class DryRunWritesNoStamp(StampCase):
    def test_dry_run_into_an_empty_repository(self):
        """@ac(WF-179:AC-04)"""
        src = self.make_source()
        target = self.make_target()
        code, out = self.run_install(src, target, "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn(f"  would write {STAMP}", out.splitlines())
        self.assertEqual(sorted(p.name for p in target.iterdir()), [".git"])

    def test_upgrade_dry_run_keeps_the_committed_stamp(self):
        """@ac(WF-179:AC-04)"""
        src = self.make_source()
        target = self.make_target()
        code, out = self.run_install(src, target)
        self.assertEqual(code, 0, out)
        self.assertTrue(self.stamp_path(target).is_file(), f"no {STAMP} after the install\n{out[-3000:]}")
        self.commit(target, "install")
        sentinel = self.write_sentinel(target)
        self.change_hook(src)
        code, out = self.run_install(src, target, "--upgrade", "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertNotIn("upgrade is refused", out)
        self.assertIn(f"  would write {STAMP}", out.splitlines())
        self.assertEqual(self.stamp_path(target).read_bytes(), sentinel)
        self.assertEqual(self.git(target, "status", "--porcelain").stdout, "")


if __name__ == "__main__":
    unittest.main()
