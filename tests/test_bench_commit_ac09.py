"""WF-110 AC-09: a run can stay local, and be committed later.  @ac(WF-110:AC-09)"""

import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

from bench_ab_support import ROOT, ab_mod
from bench_commit_support import (ALWAYS, PR, a_run, branch_of, calls, commit, commit_world, finished, git, nothing_committed,
                                  publish_mod, results_branches, tool_records, tree)


class StaysLocal(unittest.TestCase):
    def test_local_then_later(self):
        """@ac(WF-110:AC-09)"""
        w = commit_world(self)
        with nothing_committed(self, w):
            code, out, err, folder = finished(self, w, local=True)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines()[-1], f"report: {folder / 'report.md'}")
        code, out, err = commit(self, w, folder)
        self.assertEqual((code, out, err), (0, f"results: {PR}\n", ""))
        self.assertEqual(sorted(tree(w.origin, branch_of(folder))), [f"docs/benchmarks/{folder.name}/{n}" for n in ALWAYS])
        self.assertEqual(git(w.origin, "rev-parse", f"{branch_of(folder)}^").strip(), w.tip)
        self.assertEqual(len(calls(w, "gh", "pr", "create")), 1)

    def test_runs_without_data(self):
        """@ac(WF-110:AC-09)"""
        w = commit_world(self)
        for want, level, plan in ((0, "smoke", {}), (1, "quick", {"t1:oracle": {"reward": 0.0}}),
                                  (2, "quick", {"t1:model": {"model": "another"}})):
            (w.tmp / "logs" / "plan.json").write_text(json.dumps(plan))
            with self.subTest(want), nothing_committed(self, w):
                code, _, err, _ = finished(self, w, level=level)
                self.assertEqual(code, want, err)

    def test_an_interrupted_run_and_a_failed_scrub(self):
        """@ac(WF-110:AC-09)"""
        ab = ab_mod(self)
        from bench import scrub, smoke
        w = commit_world(self)
        with nothing_committed(self, w), mock.patch.object(ab, "_trials", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            finished(self, w)
        real = scrub.scrub

        def fails(folder, secrets):
            if (folder / "report.md").exists():
                raise OSError(13, "a folder that cannot be listed")
            return real(folder, secrets)
        with nothing_committed(self, w), mock.patch.object(scrub, "scrub", fails), self.assertRaises(OSError):
            finished(self, w)
        self.assertTrue(smoke)


class Refuses(unittest.TestCase):
    def refused(self, w, folder, *said, environ=None):
        with nothing_committed(self, w, folder if folder.is_dir() else None):
            code, out, err = commit(self, w, folder, environ=environ)
        self.assertEqual((code, out), (2, ""), err)
        self.assertTrue(err.startswith("publish: refused: "), err)
        for text in said:
            self.assertIn(text, err)

    def test_what_is_no_run_folder(self):
        """@ac(WF-110:AC-09)"""
        w, folder = a_run(self)
        self.refused(w, w.results / "20260101T000000Z-0000000-0000000", "no such folder")
        for name in ("validations", "20260101T000000Z-0000000", f"{folder.name}x", "20260101T000000Z-0000000-000000G"):
            other = w.results / name
            shutil.copytree(folder, other)
            with self.subTest(name):
                self.refused(w, other, "run folder")
        link = w.tmp / folder.name
        link.symlink_to(folder)
        self.refused(w, link, "link")

    def test_a_file_that_is_missing_or_is_no_file(self):
        """@ac(WF-110:AC-09)"""
        w, folder = a_run(self)
        (w.tmp / "outside").mkdir()
        for name in ALWAYS:
            path, kept = folder / name, w.tmp / "outside" / name.replace("/", "-")
            path.rename(kept)
            with self.subTest(name, what="missing"):
                self.refused(w, folder, name)
            path.symlink_to(kept)
            with self.subTest(name, what="a link"):
                with nothing_committed(self, w):
                    code, _, err = commit(self, w, folder)
                self.assertEqual(code, 2, err)
                self.assertIn(name, err)
            path.unlink()
            os.mkfifo(path)
            with self.subTest(name, what="a FIFO"), nothing_committed(self, w):
                code, _, err = commit(self, w, folder)
                self.assertEqual(code, 2, err)
                self.assertIn(name, err)
            path.unlink()
            path.mkdir()
            with self.subTest(name, what="a folder"):
                self.refused(w, folder, name)
            path.rmdir()
            kept.rename(path)
        side = folder / "a"
        side.rename(w.tmp / "outside" / "a")
        side.symlink_to(w.tmp / "outside" / "a")
        with self.subTest("a linked side"):
            self.refused(w, folder, "a/records.jsonl")

    def test_one_side_of_the_floor(self):
        """@ac(WF-110:AC-09)"""
        for side in "ab":
            w, folder = a_run(self)
            (folder / "floor" / side).mkdir(parents=True)
            (folder / "floor" / side / "records.jsonl").write_text("")
            with self.subTest(side):
                self.refused(w, folder, f"floor/{'b' if side == 'a' else 'a'}/records.jsonl")

    def test_a_file_that_is_too_large(self):
        """@ac(WF-110:AC-09)"""
        w, folder = a_run(self)
        mod = publish_mod(self)
        size = max(len((folder / n).read_bytes()) for n in ALWAYS)
        with mock.patch.object(mod, "MAX_FILE", size):
            (folder / "report.md").write_text("x" * (size + 1))
            self.refused(w, folder, "report.md", "too large")

    def test_what_is_no_manifest(self):
        """@ac(WF-110:AC-09)"""
        w, folder = a_run(self)
        path = folder / "manifest.json"
        good = json.loads(path.read_text())
        rows = {"not JSON": "{", "not an object": "[]", "another run's": {**good, "run": "20260101T000000Z-0000000-0000000"},
                "no auth mode": {**good, "auth": "password"}, "an auth mode that is no text": {**good, "auth": ["subscription"]},
                "a key is missing": {k: v for k, v in good.items() if k != "level"}, "one too many": {**good, "more": 1},
                "a base that is no object": {**good, "base": "base"}, "a base without a commit": {**good, "base": {"ref": "base"}},
                "a commit that is no text": {**good, "head": {**good["head"], "commit": 5}},
                "a commit that is no hash": {**good, "base": {**good["base"], "commit": "main"}},
                "a ref that is no text": {**good, "base": {**good["base"], "ref": None}},
                **{f"a {k} that is no text": {**good, k: 5} for k in ("level", "model", "machine")}}
        for name, content in rows.items():
            path.write_text(content if isinstance(content, str) else json.dumps(content))
            with self.subTest(name):
                self.refused(w, folder, "manifest.json")

    def test_a_branch_that_exists(self):
        """@ac(WF-110:AC-09)  Here, or only on ``origin``; also one not made by the benchmark."""
        for where in ("here", "origin"):
            w, folder = a_run(self)
            repo = w.repo if where == "here" else w.origin
            git(repo, "branch", branch_of(folder), "base" if where == "here" else "head")
            before = git(repo, "rev-parse", branch_of(folder))
            with self.subTest(where):
                code, _, err = commit(self, w, folder)
                self.assertEqual(code, 2, err)
                self.assertIn(branch_of(folder), err)
                self.assertEqual(git(repo, "rev-parse", branch_of(folder)), before)
                self.assertEqual((calls(w, "git", "push"), tool_records(w, "gh")), ([], []))
        w, folder = a_run(self)
        self.assertEqual(commit(self, w, folder)[0], 0)
        self.assertEqual(commit(self, w, folder)[0], 2)
        self.assertEqual(len(calls(w, "gh", "pr", "create")), 1)

    def test_a_branch_made_meanwhile(self):
        """@ac(WF-110:AC-09)  By another command, after the check: it is not written over."""
        w, folder = a_run(self)
        path = w.repo / ".git" / "refs" / "heads" / branch_of(folder)
        path.parent.mkdir(parents=True)
        theirs = git(w.repo, "rev-parse", "head").strip()
        w.tell({"git commit-tree": {"write": {str(path): theirs + "\n"}}})
        code, _, err = commit(self, w, folder)
        self.assertEqual(code, 1, err)
        self.assertEqual(git(w.repo, "rev-parse", branch_of(folder)).strip(), theirs)
        self.assertEqual(calls(w, "git", "push"), [])

    def test_no_base_to_build_on(self):
        """@ac(WF-110:AC-09)"""
        w, folder = a_run(self)
        w.origin.rename(w.tmp / "away.git")
        code, _, err = commit(self, w, folder)  # the default branch is not main, and nobody said which it is
        self.assertEqual(code, 2, err)
        self.assertIn("origin", err)
        self.assertEqual(results_branches(w.repo), [])


class Script(unittest.TestCase):
    def test_it_runs_as_a_script(self):
        """@ac(WF-110:AC-09)  From any folder."""
        publish_mod(self)
        p = subprocess.run([sys.executable, str(ROOT / "bench" / "publish.py"), "--help"], cwd="/", capture_output=True,
                           text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("--gh", p.stdout)


if __name__ == "__main__":
    unittest.main()
