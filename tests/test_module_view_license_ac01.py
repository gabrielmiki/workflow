"""WF-157 AC-01: every tracked top-level entry is in REPO_TREE, ``LICENSE`` with what it holds."""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import module_view  # noqa: E402


class TheRepositoryTree(unittest.TestCase):
    def test_the_check_passes_and_license_is_in_repo_tree(self):
        """@ac(WF-157:AC-01)"""
        top = module_view.tracked_top()  # no skip: without git the check would pass by saying nothing
        self.assertIsNotNone(top, "not a git checkout, or git is missing")
        self.assertIn("LICENSE", top)
        p = subprocess.run([sys.executable, str(ROOT / "tools" / "module_view.py"), "--check"], cwd=ROOT,
                           capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), "module_view --check")
        holds = dict(module_view.REPO_TREE).get("LICENSE", "")
        self.assertIn("LICENSE", [name for name, _ in module_view.REPO_TREE])
        self.assertTrue(holds.strip(), "LICENSE has no text saying what it holds")


if __name__ == "__main__":
    unittest.main()
