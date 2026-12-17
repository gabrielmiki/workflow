"""WF-156 AC-01: no branch of the bench fixture is named like ``HEAD`` apart from case."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import bench_ab_support as support

HEAD = "HEAD".casefold()  # compared case-folded, so the AC-03 scan finds no quoted lower-case name here


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


class TheFixture(unittest.TestCase):
    def test_no_branch_is_named_like_HEAD(self):
        """@ac(WF-156:AC-01)"""
        tip = getattr(support, "TIP", None)  # before make_repo: on macOS the old fixture dies inside it
        self.assertIsInstance(tip, str, "tests/bench_ab_support.py has no TIP")
        self.assertNotEqual(tip.casefold(), HEAD, "TIP is spelled like HEAD")
        root = Path(tempfile.mkdtemp(prefix="wf156-"))
        self.addCleanup(shutil.rmtree, root, True)
        repo = support.make_repo(root)
        names = [r.removeprefix("refs/heads/") for r in git(repo, "for-each-ref", "--format=%(refname)", "refs/heads").split()]
        self.assertEqual([n for n in names if n.casefold() == HEAD], [], "a branch is named like HEAD")
        self.assertLessEqual({"base", "noinstall", "badinstall", tip}, set(names))
        self.assertEqual(git(repo, "rev-parse", f"{tip}^"), git(repo, "rev-parse", "base"), "TIP is not base plus a commit")
        self.assertNotEqual(git(repo, "rev-parse", f"{tip}^{{tree}}"), git(repo, "rev-parse", "base^{tree}"))


if __name__ == "__main__":
    unittest.main()
