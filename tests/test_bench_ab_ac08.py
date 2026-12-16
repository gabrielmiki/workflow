"""WF-101 AC-08: transcripts and logs stay local.  @ac(WF-101:AC-08)"""

import shutil
import subprocess
import unittest
from pathlib import Path

from bench_ab_support import ROOT, TIP, ab_mod, floors_flag, local_flag, run, tool_records, world


class StaysLocal(unittest.TestCase):
    def test_a_run_in_the_default_results_folder_is_ignored_by_git(self):
        """@ac(WF-101:AC-08)"""
        ab = ab_mod(self)
        w = world(self, tasks=("t1", "t2"), repo=False)
        # WF-110: this repository has a real origin, so a git that would reach it fails instead.
        shim = w.tmp / "shim" / "git"
        lines = shim.read_text().splitlines()
        lines.insert(-1, "if {'push', 'fetch', 'ls-remote'} & set(sys.argv): sys.exit(1)")
        shim.write_text("\n".join(lines) + "\n")
        results = ROOT / "bench" / "results"
        before = set(results.iterdir()) if results.is_dir() else set()
        args = ["HEAD", "HEAD", "--level", "quick", "--tasks", str(w.suite), "--harbor", w.harbor,
                "--docker", str(w.docker), "--gh", str(w.gh), *floors_flag(w), *local_flag()]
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
            self.assertEqual(tool_records(w, "gh"), [])
            self.assertFalse([r for r in tool_records(w, "git") if {"push", "fetch", "ls-remote"} & set(r["argv"])])
        finally:
            after = set(results.iterdir()) if results.is_dir() else set()
            for p in after - before:
                shutil.rmtree(p, ignore_errors=True)


class CwdIndependent(unittest.TestCase):
    def test_the_default_results_folder_ignores_the_cwd(self):
        """@ac(WF-101:AC-08)"""
        import os
        import tempfile
        ab_mod(self)
        w = world(self, tasks=("t1",))
        args = ["base", TIP, "--level", "quick", "--tasks", str(w.suite), "--harbor", w.harbor,
                "--docker", str(w.docker), *floors_flag(w), *local_flag()]
        old = os.getcwd()
        with tempfile.TemporaryDirectory(prefix="wf101-cwd-") as cwd:
            os.chdir(cwd)
            try:
                code, _, err = run(self, w, args)
            finally:
                os.chdir(old)
            self.assertEqual(code, 0, err)
            self.assertFalse((Path(cwd) / "bench").exists())
        runs = list((w.repo / "bench" / "results").iterdir())
        self.assertEqual(len(runs), 1)
        self.assertTrue((runs[0] / "report.md").is_file())


if __name__ == "__main__":
    unittest.main()
