"""WF-179 AC-02: an upgrade rewrites the stamp; a refused upgrade leaves it alone."""

import json
import unittest

from install_stamp_support import STAMP, StampCase


class UpgradeRewritesStamp(StampCase):
    def installed(self):
        """A source at C1 and a target installed from it, committed (the stamp present)."""
        src = self.make_source()
        target = self.make_target()
        code, out = self.run_install(src, target)
        self.assertEqual(code, 0, out)
        self.assertTrue(self.stamp_path(target).is_file(), f"no {STAMP} after the install\n{out[-3000:]}")
        self.commit(target, "install")
        return src, target

    def upgrade_to_c2(self, src, target):
        self.change_hook(src)
        c2 = self.commit(src, "C2")
        code, out = self.run_install(src, target, "--upgrade")
        self.assertNotIn("upgrade is refused", out)
        self.assertIn(code, (0, 3), out)
        self.assertIn("replace .claude/hooks/pretooluse.py", out)
        stamp = self.read_stamp(target, out)
        self.assertEqual(stamp["mode"], "upgrade")
        self.assertEqual(stamp["commit"], c2)
        return out

    def test_upgrade_over_a_hand_edited_stamp_updates_it(self):
        """@ac(WF-179:AC-02)"""
        src, target = self.installed()
        path = self.stamp_path(target)
        path.write_text(path.read_text() + "# edited by hand\n")
        out = self.upgrade_to_c2(src, target)
        self.assertIn(f"  update {STAMP}", out.splitlines())

    def test_upgrade_of_an_install_without_a_stamp_adds_it(self):
        """@ac(WF-179:AC-02)"""
        src, target = self.installed()
        self.stamp_path(target).unlink()
        self.commit(target, "an install from before WF-179")
        out = self.upgrade_to_c2(src, target)
        self.assertIn(f"  add {STAMP}", out.splitlines())

    def test_refused_upgrade_leaves_the_stamp_alone(self):
        """@ac(WF-179:AC-02)"""
        src, target = self.installed()
        before = self.stamp_path(target).read_bytes()
        state = target / ".harness/run/state"
        state.mkdir(parents=True, exist_ok=True)
        (state / "WF-1.json").write_text(json.dumps({"status": "in_progress"}))
        self.change_hook(src)
        self.commit(src, "C2")
        code, out = self.run_install(src, target, "--upgrade")
        self.assertEqual(code, 1, out)
        self.assertIn("upgrade is refused", out)
        self.assertEqual(self.stamp_path(target).read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
