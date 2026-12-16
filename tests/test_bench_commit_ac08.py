"""WF-110 AC-08: a PR that cannot be opened keeps the branch.  @ac(WF-110:AC-08)"""

import shlex
import subprocess
import time
import unittest
from unittest import mock

from bench_ab_support import GIT, TIP, ctrl_c, rev
from bench_commit_support import (PR, a_run, branch_of, calls, commit, commit_world, finished, git, printed_command,
                                  publish_mod, results_branches, tool_records)

SAID = "secret words of the tool"


class Kept(unittest.TestCase):
    def kept(self, w, folder, parent=None):
        self.assertEqual(results_branches(w.repo), [branch_of(folder)])
        self.assertEqual(git(w.repo, "rev-parse", f"{branch_of(folder)}^").strip(), parent or w.tip)

    def finish(self, w, folder, command):
        """The printed command, run by a shell at the repository's root, does what was left out."""
        w.tell({})
        before = len(calls(w, "gh", "pr", "create"))
        p = subprocess.run(command, shell=True, cwd=w.repo, env=w.environ, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(rev(w.origin, branch_of(folder)), rev(w.repo, branch_of(folder)))
        self.assertIn(PR, p.stdout)
        made = calls(w, "gh", "pr", "create")[before:]
        self.assertEqual(len(made), 1)
        return made[0]["argv"]

    def test_the_push_or_gh_fails(self):
        """@ac(WF-110:AC-08)  From both commands."""
        for name, code in (("git push", 7), ("gh pr create", 9)):
            for by in ("ab", "publish"):
                with self.subTest(name, by=by):
                    w = commit_world(self)
                    if by == "publish":
                        w, folder = a_run(self, w)
                    w.tell({name: {"exit": code, "says": SAID}})
                    if by == "ab":
                        got, out, err, folder = finished(self, w)
                    else:
                        got, out, err = commit(self, w, folder)
                    self.assertEqual(got, 0 if by == "ab" else 1, err)
                    self.assertNotIn(SAID, out + err)
                    self.assertNotIn(PR, out)
                    self.assertIn(f"exit {code}", err)
                    self.kept(w, folder)
                    argv = self.finish(w, folder, printed_command(err))
                    self.assertEqual(argv[argv.index("--title") + 1], f"bench: results of {folder.name}")

    def test_the_printed_command_goes_to_this_repository(self):
        """@ac(WF-110:AC-08)  Also in a shell that has ``GH_REPO``."""
        w, folder = a_run(self)
        w.environ["GH_REPO"] = "someone/else"
        w.tell({"gh pr create": {"exit": 1}})
        code, _, err = commit(self, w, folder)
        self.assertEqual(code, 1, err)
        self.finish(w, folder, printed_command(err))
        self.assertEqual([r["vars"]["GH_REPO"] for r in calls(w, "gh", "pr", "create")], [None, None])

    def test_gh_is_missing(self):
        """@ac(WF-110:AC-08)"""
        w, folder = a_run(self)
        code, _, err = commit(self, w, folder, gh="/nonexistent/gh")
        self.assertEqual(code, 1, err)
        self.kept(w, folder)
        self.assertEqual(results_branches(w.origin), [branch_of(folder)])
        command = printed_command(err)
        self.assertIn("/nonexistent/gh pr create", command)
        self.finish(w, folder, command.replace("/nonexistent/gh", str(w.gh)))

    def test_origin_cannot_be_reached(self):
        """@ac(WF-110:AC-08)  The branch starts at the last tip this checkout knows."""
        for default, head_ref in (("trunk", True), ("main", False)):
            with self.subTest(default):
                w, folder = a_run(self, commit_world(self, default=default, head_ref=head_ref))
                away = w.tmp / "away.git"
                w.origin.rename(away)
                code, _, err = commit(self, w, folder)
                self.assertEqual(code, 1, err)
                away.rename(w.origin)
                self.kept(w, folder, parent=w.known)
                self.finish(w, folder, printed_command(err))

    def test_a_tool_that_does_not_answer(self):
        """@ac(WF-110:AC-08)  Its own child, which holds its output open, does not keep the step waiting."""
        mod = publish_mod(self)
        self.assertEqual(mod.TIMEOUT, 120)
        for name in ("git push", "gh pr create"):
            with self.subTest(name), mock.patch.object(mod, "TIMEOUT", 2):
                w, folder = a_run(self)
                w.tell({name: {"sleep": 50}})
                began = time.monotonic()
                code, _, err = commit(self, w, folder)
                self.assertLess(time.monotonic() - began, 20)
                self.assertEqual(code, 1, err)
                self.assertIn("no answer in 2 s", err)
                self.kept(w, folder)
                self.finish(w, folder, printed_command(err))

    def test_the_same_from_a_run(self):
        """@ac(WF-110:AC-08)  ``ab.py`` still exits 0: the report is written."""
        mod = publish_mod(self)
        for name in ("origin is away", "gh is missing", "git push", "git ls-remote", "git fetch"):
            with self.subTest(name), mock.patch.object(mod, "TIMEOUT", 2):
                w = commit_world(self, head_ref=True)
                extra = ["--gh", "/nonexistent/gh"] if name == "gh is missing" else []
                w.tell({name: {"sleep": 50}})
                if name == "origin is away":
                    w.origin.rename(w.tmp / "away.git")
                code, out, err, folder = finished(self, w, *extra)
                self.assertEqual(code, 0, err)
                self.assertIn(f"report: {folder / 'report.md'}", out)
                if name in ("git ls-remote", "git fetch"):  # slow to answer once, and the push still works
                    self.assertEqual(err, "")
                    self.assertEqual(results_branches(w.origin), [branch_of(folder)])
                else:
                    self.assertIn("pr create", printed_command(err))
                self.kept(w, folder, parent=w.tip if name in ("gh is missing", "git push") else w.known)

    def test_a_pre_push_hook_that_refuses(self):
        """@ac(WF-110:AC-08)  It runs as for any push."""
        w, folder = a_run(self)
        hook = w.repo / ".git" / "hooks" / "pre-push"
        hook.parent.mkdir(exist_ok=True)
        ran = w.tmp / "hook-ran"
        hook.write_text(f"#!/bin/sh\ntouch '{ran}'\nexit 1\n")
        hook.chmod(0o755)
        code, _, err = commit(self, w, folder)
        self.assertEqual(code, 1, err)
        self.assertTrue(ran.exists())
        self.kept(w, folder)
        self.assertEqual(results_branches(w.origin), [])
        hook.write_text("#!/bin/sh\nexit 0\n")
        self.finish(w, folder, printed_command(err))

    def test_a_comment_that_fails_does_not_stop_the_commit(self):
        """@ac(WF-110:AC-08)"""
        w = commit_world(self)
        w.tell({"gh pr comment": {"exit": 4, "says": SAID}})
        code, out, err, folder = finished(self, w, "--pr", "5")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines()[-1], f"results: {PR}")
        self.assertIn("not posted", err)
        self.assertIn("exit 4", err)
        self.assertNotIn(SAID, err)
        self.assertEqual(results_branches(w.origin), [branch_of(folder)])

    def test_an_origin_without_a_head(self):
        """@ac(WF-110:AC-08)  It answers, and names no default branch: the last one known here."""
        w, folder = a_run(self, commit_world(self, head_ref=True))
        (w.origin / "HEAD").write_text("ref: refs/heads/gone\n")
        code, _, err = commit(self, w, folder)
        self.assertEqual((code, err), (0, ""))
        self.kept(w, folder, parent=w.known)

    def test_ctrl_c_during_the_push(self):
        """@ac(WF-110:AC-08)  Its process and that one's child end too, and the branch stays."""
        import os
        import threading
        w, folder = a_run(self)
        pids = w.tmp / "pids"
        w.tell({"git push": {"sleep": 50, "pids": str(pids)}})
        stop = ctrl_c(self)

        def press():
            while not (pids.exists() and pids.read_text().endswith("\n")):
                time.sleep(0.05)
            stop()
        threading.Thread(target=press, daemon=True).start()
        with self.assertRaises(KeyboardInterrupt):
            commit(self, w, folder)
        self.kept(w, folder)
        for pid in pids.read_text().split():
            for _ in range(100):
                state = subprocess.run(["ps", "-o", "stat=", "-p", pid], capture_output=True, text=True).stdout.strip()
                if not state or state.startswith("Z"):
                    break
                time.sleep(0.05)
            else:
                os.kill(int(pid), 9)
                self.fail(f"process {pid} is still there: {state}")

    def test_a_hostile_ref(self):
        """@ac(WF-110:AC-08)  The printed command gives gh the exact text and runs nothing else."""
        w = commit_world(self)
        left = w.tmp / "left-by-the-ref"
        ref = f"it's;touch${{IFS}}{left.name}$(touch${{IFS}}{left.name})`touch${{IFS}}{left.name}`"
        subprocess.run([*GIT, "-C", str(w.repo), "branch", ref, TIP], check=True)
        w.tell({"gh pr create": {"exit": 1}})
        code, _, err, folder = finished(self, w, head=ref)
        self.assertEqual(code, 0, err)
        asked = calls(w, "gh", "pr", "create")[0]["argv"]
        self.assertIn(f"- Head: `{ref}` (", asked[asked.index("--body") + 1])
        self.assertEqual(self.finish(w, folder, printed_command(err)), asked)
        self.assertEqual([p for p in (w.repo / left.name, left) if p.exists()], [])

    def test_the_commit_cannot_be_made(self):
        """@ac(WF-110:AC-08)  No branch to keep: the command is the one that tries again."""
        for name in ("hash-object", "read-tree", "update-index", "write-tree", "commit-tree", "update-ref"):
            for by in ("ab", "publish"):
                with self.subTest(name, by=by):
                    w = commit_world(self)
                    if by == "publish":
                        w, folder = a_run(self, w)
                    w.tell({f"git {name}": {"exit": 3, "says": SAID}})
                    if by == "ab":
                        got, _, err, folder = finished(self, w)
                    else:
                        got, _, err = commit(self, w, folder)
                    self.assertEqual(got, 0 if by == "ab" else 1, err)
                    self.assertNotIn(SAID, err)
                    self.assertEqual(results_branches(w.repo) + results_branches(w.origin), [])
                    self.assertEqual(tool_records(w, "gh"), [])
                    words = shlex.split(printed_command(err))
                    self.assertEqual(words, ["python3", "bench/publish.py", str(folder)])
                    w.tell({})
                    got, _, err = commit(self, w, words[2])
                    self.assertEqual((got, err), (0, ""))


if __name__ == "__main__":
    unittest.main()
