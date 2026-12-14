"""WF-110 AC-02: the measured PR's branch is untouched.  @ac(WF-110:AC-02)"""

import subprocess
import unittest

from bench_ab_support import rev
from bench_commit_support import branch_of, calls, commit_world, finished, git, refs, results_branches, state, tool_records


class Untouched(unittest.TestCase):
    def test_the_checkout_and_every_other_branch(self):
        """@ac(WF-110:AC-02)  From a checkout on the measured branch, with changes of every kind."""
        w = commit_world(self)
        git(w.repo, "switch", "-q", "head")
        (w.repo / "README.md").write_text("staged\n")
        git(w.repo, "add", "README.md")
        (w.repo / "README.md").write_text("not staged\n")
        (w.repo / "new.txt").write_text("untracked\n")
        (w.repo / ".git" / "FETCH_HEAD").write_text("a fetch of the owner's\n")
        git(w.repo, "tag", "-a", "-m", "local only", "v9", "head")  # a push that follows tags would take it along
        for name, value in (("push.followTags", "true"), ("push.autoSetupRemote", "true")):
            subprocess.run(["git", "config", "-f", str(w.gitconfig), name, value], check=True)
        git(w.repo, "status")  # refreshes the index once, so the run's own reads have nothing to refresh
        before = state(w)
        self.assertEqual(before["status"], "MM README.md\n?? new.txt\n")
        code, _, err, folder = finished(self, w, "--pr", "5")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(state(w), before)
        self.assertEqual(results_branches(w.origin), [branch_of(folder)], "it was not committed")
        self.assertEqual(rev(w.origin, "head"), rev(w.repo, "head"))
        self.assertEqual(len(calls(w, "git", "push")), 1)
        self.assertEqual([r["argv"][:3] for r in tool_records(w, "gh")][0], ["pr", "comment", "5"])
        self.assertEqual(len(tool_records(w, "gh")), 2)

    def test_after_a_failure(self):
        """@ac(WF-110:AC-02)  Nothing of the step's own is left behind."""
        for told in ("fetch", "commit-tree", "update-ref", "push"):
            with self.subTest(told):
                w = commit_world(self)
                before = refs(w.repo)
                w.tell({f"git {told}": {"exit": 1}})
                code, _, err, _ = finished(self, w)
                self.assertEqual(code, 0, err)
                self.assertTrue(calls(w, "git", told), "the step never came to it")
                self.assertEqual(refs(w.repo), before)
                self.assertEqual([p.name for p in (w.repo / ".git").iterdir() if "lock" in p.name or "tmp" in p.name], [])


if __name__ == "__main__":
    unittest.main()
