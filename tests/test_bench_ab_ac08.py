"""WF-101 AC-08: transcripts and logs stay local.  @ac(WF-101:AC-08)"""

import shutil
import subprocess
import unittest

from bench_ab_support import ROOT, ab_mod, run, world


class StaysLocal(unittest.TestCase):
    def test_a_run_in_the_default_results_folder_is_ignored_by_git(self):
        """@ac(WF-101:AC-08)"""
        ab = ab_mod(self)
        w = world(self, tasks=("t1", "t2"), repo=False)
        results = ROOT / "bench" / "results"
        before = set(results.iterdir()) if results.is_dir() else set()
        args = ["HEAD", "HEAD", "--level", "quick", "--tasks", str(w.suite), "--harbor", w.harbor,
                "--docker", str(w.docker)]
        try:
            code, _, err = run(self, w, args, root=ab.ROOT)
            after = set(results.iterdir()) if results.is_dir() else set()
            new = sorted(after - before)
            self.assertEqual(code, 0, err)
            self.assertEqual(len(new), 1, new)
            run_dir = new[0]
            for rel in ("jobs", "a/records.jsonl", "b/records.jsonl", "report.md"):
                self.assertTrue((run_dir / rel).exists(), rel)
            status = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain",
                                     "--untracked-files=all", "--", "bench/results"],
                                    capture_output=True, text=True, check=True).stdout
            self.assertEqual(status, "")
        finally:
            after = set(results.iterdir()) if results.is_dir() else set()
            for p in after - before:
                shutil.rmtree(p, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
