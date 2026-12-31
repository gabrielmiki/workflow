"""WF-179 AC-01: an install writes the stamp naming the harness source."""

import unittest

from install_stamp_support import HEADER, STAMP, StampCase


class InstallWritesStamp(StampCase):
    def assertInstallStamp(self, src, target, out, low, high):
        """The stamp of an install from ``src``, a clean checkout on ``main``: header, exact keys, ``  add`` line."""
        commit = self.git(src, "rev-parse", "HEAD").stdout.strip()
        stamp = self.read_stamp(target, out)
        self.assertTrue(self.stamp_path(target).read_text().startswith(HEADER))
        self.assertEqual(set(stamp), {"mode", "branch", "commit", "dirty", "installed"})
        self.assertEqual(stamp["mode"], "install")
        self.assertEqual(stamp["branch"], "main")
        self.assertEqual(stamp["commit"], commit)
        self.assertIs(stamp["dirty"], False)
        self.assertInstalledIn(stamp["installed"], low, high)
        self.assertIn(f"  add {STAMP}", out.splitlines())

    def test_install_writes_the_stamp(self):
        """@ac(WF-179:AC-01)"""
        src = self.make_source()
        target = self.make_target()
        code, out, low, high = self.timed_install(src, target)
        self.assertEqual(code, 0, out)
        self.assertInstallStamp(src, target, out, low, high)

    def test_skip_existing_keeps_own_files_and_writes_the_stamp(self):
        """@ac(WF-179:AC-01)"""
        src = self.make_source()
        target = self.make_target()
        (target / "AGENTS.md").write_text("ours\n")
        code, out, low, high = self.timed_install(src, target, "--skip-existing")
        self.assertEqual(code, 0, out)
        self.assertIn("keep AGENTS.md", out)
        self.assertEqual((target / "AGENTS.md").read_text(), "ours\n")
        self.assertInstallStamp(src, target, out, low, high)

    def test_symlinked_stamp_is_replaced_not_followed(self):
        """@ac(WF-179:AC-01)"""
        src = self.make_source()
        target = self.make_target()
        outside = self.tmp / "outside.txt"
        outside.write_text("precious\n")
        link = self.stamp_path(target)
        link.parent.mkdir(parents=True)
        link.symlink_to(outside)
        code, out, low, high = self.timed_install(src, target)
        self.assertEqual(code, 0, out)
        self.assertEqual(outside.read_text(), "precious\n")
        self.assertFalse(link.is_symlink())
        self.assertEqual(self.read_stamp(target, out)["mode"], "install")

    def test_stamp_of_a_non_ascii_branch_is_valid_toml(self):
        """@ac(WF-179:AC-01)"""
        src = self.make_source()
        self.git(src, "switch", "-q", "-c", "feature/caf\u00e9-\U0001F680")
        target = self.make_target()
        code, out = self.run_install(src, target)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read_stamp(target, out)["branch"], "feature/caf\u00e9-\U0001F680")


if __name__ == "__main__":
    unittest.main()
