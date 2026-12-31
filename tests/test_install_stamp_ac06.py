"""WF-179 AC-06: a source that is not its own git checkout still installs, with an empty commit."""

import unittest
from pathlib import Path

from install_stamp_support import StampCase


class NotACheckout(StampCase):
    def install_from(self, src):
        target = self.make_target()
        code, out = self.run_install(src, target)
        self.assertEqual(code, 0, out)
        self.assertIn("h config: ok", out)
        return self.read_stamp(target, out)

    def test_export_outside_any_repository(self):
        """@ac(WF-179:AC-06)"""
        src = self.make_source(git=False)
        self.assertNotEqual(self.git(src, "rev-parse", check=False).returncode, 0)
        stamp = self.install_from(src)
        self.assertEqual(stamp["commit"], "")
        self.assertEqual(stamp["branch"], "")
        self.assertNotIn("dirty", stamp)

    def test_export_nested_in_another_repository(self):
        """@ac(WF-179:AC-06)"""
        outer = self.tmp / "outer"
        outer.mkdir()
        self.git(outer, "init", "-q", "-b", "main")
        (outer / "README.md").write_text("outer\n")
        self.commit(outer, "outer")
        src = self.make_source(outer / "vendor" / "harness", git=False)
        top = self.git(src, "rev-parse", "--show-toplevel").stdout.strip()
        self.assertEqual(Path(top).resolve(), outer.resolve())
        stamp = self.install_from(src)
        self.assertEqual(stamp["commit"], "")
        self.assertEqual(stamp["branch"], "")
        self.assertNotIn("dirty", stamp)

    def test_detached_head(self):
        """@ac(WF-179:AC-06)"""
        src = self.make_source()
        commit = self.git(src, "rev-parse", "HEAD").stdout.strip()
        self.git(src, "checkout", "-q", "--detach")
        stamp = self.install_from(src)
        self.assertEqual(stamp["commit"], commit)
        self.assertEqual(stamp["branch"], "")
        self.assertIs(stamp["dirty"], False)


if __name__ == "__main__":
    unittest.main()
