"""WF-110 AC-01: a run's data arrives on its own branch and PR.  @ac(WF-110:AC-01)"""

import json
import subprocess
import unittest
from pathlib import Path

from bench_ab_support import MODEL, TIP, TOKENS, floor_module, rev
from bench_bad_support import BAD_TREE, NAME, TASK, bad, bad_world, good
from bench_commit_support import (ALWAYS, AUTHOR, ELSEWHERE, FLOOR_RECORDS, HOME, PR, URL, a_run, branch_of, calls, commit, commit_world,
                                  finished, git, publish_mod, results_branches, tool_records, tree, with_origin)


class Arrives(unittest.TestCase):
    def check(self, w, folder, names):
        """The results branch on ``origin``: one commit on the remote's tip, which adds exactly ``names``."""
        branch = branch_of(folder)
        self.assertEqual(results_branches(w.origin), [branch])
        self.assertEqual(git(w.origin, "rev-parse", f"{branch}^@").split(), [w.tip])
        self.assertNotEqual(w.tip, w.known)
        want = {f"docs/benchmarks/{folder.name}/{n}": (folder / n).read_bytes() for n in names}
        self.assertEqual(tree(w.origin, branch), want)
        modes = {line.split()[0] for line in git(w.origin, "ls-tree", "-r", branch, "--", "docs/benchmarks").splitlines()}
        self.assertEqual(modes, {"100644"})
        self.assertEqual(rev(w.repo, branch), rev(w.origin, branch))

    def test_a_run_with_a_stored_floor(self):
        """@ac(WF-110:AC-01)"""
        w = commit_world(self)
        code, out, err, folder = finished(self, w)
        self.assertEqual((code, err), (0, ""))
        self.check(w, folder, ALWAYS)
        self.assertEqual(out.splitlines()[-2:], [f"report: {folder / 'report.md'}", f"results: {PR}"])
        entry = json.loads((folder / "noise-floor.json").read_text())
        self.assertEqual((entry["pairs"], entry["floor"]), (w.planted.pairs, w.planted.values))

    def test_a_run_that_computed_its_floor(self):
        """@ac(WF-110:AC-01)"""
        w = commit_world(self)
        w.plant = False
        code, _, err, folder = finished(self, w)
        self.assertEqual((code, err), (0, ""))
        self.check(w, folder, ALWAYS + FLOOR_RECORDS)
        stored = list(w.floors.iterdir())
        self.assertEqual([(folder / "noise-floor.json").read_bytes()], [p.read_bytes() for p in stored])
        floor, entry = floor_module(), json.loads((folder / "noise-floor.json").read_text())
        self.assertIsNotNone(floor.load(w.floors, entry["key"])[0])

    def test_a_run_whose_floor_is_not_stored(self):
        """@ac(WF-110:AC-01)"""
        w = commit_world(self, plan={"t1:checksum": None})
        w.plant = False
        code, _, err, folder = finished(self, w)
        self.assertEqual(code, 0, err)
        self.check(w, folder, ALWAYS + FLOOR_RECORDS)
        self.assertFalse(w.floors.exists())

    def validating(self, **kw):
        plan = {f"{TASK}:base": [good()] * 9, f"{TASK}:variant:{NAME}": [bad()] * 3, **kw}
        w = bad_world(self, plan=plan)
        publish_mod(self)
        with_origin(self, w)
        return w, *finished(self, w, level="full", head=f"variant:{NAME}")

    def test_a_run_that_validates(self):
        """@ac(WF-110:AC-01)"""
        w, code, _, err, folder = self.validating()
        self.assertEqual((code, err), (0, ""))
        self.check(w, folder, ALWAYS + FLOOR_RECORDS + ["validation.json"])
        stored = list((w.results / "validations").iterdir())
        self.assertEqual([(folder / "validation.json").read_bytes()], [p.read_bytes() for p in stored])

    def test_a_run_that_validates_and_cannot_store_it(self):
        """@ac(WF-110:AC-01)  The entry is whole, stored or not."""
        w, code, _, err, folder = self.validating(**{f"{TASK}:checksum": None})
        self.assertEqual(code, 0, err)
        self.assertFalse((w.results / "validations").exists())
        self.check(w, folder, ALWAYS + FLOOR_RECORDS + ["validation.json"])
        entry = json.loads((folder / "validation.json").read_text())
        self.assertEqual((entry["run"], entry["key"]["task_hash"]), (folder.name, None))

    def test_a_run_that_does_not_validate_has_no_validation(self):
        """@ac(WF-110:AC-01)"""
        w, code, _, err, folder = self.validating(**{f"{TASK}:variant:{NAME}": [good(tree=BAD_TREE)] * 3})
        self.assertEqual(code, 0, err)
        self.check(w, folder, ALWAYS + FLOOR_RECORDS)

    def test_a_run_without_a_comparable_pair(self):
        """@ac(WF-110:AC-01)  Every trial of one side is an error: the records files are empty."""
        w = commit_world(self)
        failed = {"exception": "boom", "exception_type": "RuntimeError", "reward": None, "agent_started": False, "harness": None}
        (w.tmp / "logs" / "plan.json").write_text(json.dumps({"*:model": [failed] * 4}))
        code, _, err, folder = finished(self, w)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual((folder / "a" / "records.jsonl").read_bytes(), b"")
        self.check(w, folder, ALWAYS)

    def test_a_run_the_cap_cut_short(self):
        """@ac(WF-110:AC-01)"""
        w = commit_world(self, tasks=("t1", "t2"))
        code, _, err, folder = finished(self, w, "--trial-cap", "1", "--run-cap", "1.6")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("## Not started: the run cap", (folder / "report.md").read_text())
        self.check(w, folder, ALWAYS)


class ThePr(unittest.TestCase):
    def test_what_gh_is_asked(self):
        """@ac(WF-110:AC-01) @ac(WF-158:AC-02)  One call, to gh's own default repository and base."""
        for url, head in ((URL, "me:{}"), ("git@github.com:me/x.git", "me:{}"), ("ssh://git@github.com/me/x", "me:{}"),
                          ("https://user:s3cret-in-url@github.com/me/x", "me:{}"), ("/somewhere/on/disk", "{}")):
            with self.subTest(url):
                w = commit_world(self, url=url)
                code, out, err, folder = finished(self, w)
                self.assertEqual((code, err), (0, ""))
                self.assertNotIn("s3cret-in-url", out + err)
                base, tip = rev(w.repo, "base")[:7], rev(w.repo, TIP)[:7]
                body = (f"The data of the benchmark run `{folder.name}` (NFR-91-03), scanned for credentials, the home path, the "
                        f"username and the host name (NFR-91-09).\n\n- Base: `base` ({base})\n- Head: `{TIP}` ({tip})\n"
                        f"- Level quick, model {MODEL}, machine unlabelled\n\n"
                        f"Benchmark not validated for base ({base}): no known-bad run has met the rule.\n")
                self.assertEqual([r["argv"] for r in tool_records(w, "gh")],
                                 [["pr", "create", "--head", head.format(branch_of(folder)), "--title",
                                   f"bench: results of {folder.name}", "--body", body]])
                self.assertEqual(Path(tool_records(w, "gh")[0]["cwd"]).resolve(), Path(w.repo).resolve())  # /var is /private/var on macOS

    def test_the_commits_message_and_its_author(self):
        """@ac(WF-110:AC-01)  Also with an identity that names the user, and with none."""
        for identity in (None, "jdoe"):
            with self.subTest(identity):
                w = commit_world(self)
                w.environ["TZ"] = "Asia/Tokyo"  # the commit does not say where the machine is
                w.environ.update({"GIT_AUTHOR_DATE": "2026-01-02T03:04:05+0900", "GIT_COMMITTER_DATE": "2026-01-02T03:04:05+0900"})
                if identity:
                    for name, value in (("name", identity), ("email", f"{identity}@thinkpad.lan")):
                        subprocess.run(["git", "config", "-f", str(w.gitconfig), f"user.{name}", value], check=True)
                    w.environ.update({"GIT_AUTHOR_NAME": identity, "GIT_COMMITTER_EMAIL": f"{identity}@thinkpad.lan"})
                code, _, err, folder = finished(self, w)
                self.assertEqual((code, err), (0, ""))
                said = git(w.origin, "log", "-1", "--format=%an <%ae>%n%cn <%ce>%n%ad%n%cd%n%B", "--date=format:%z", branch_of(folder))
                self.assertEqual(said.rstrip("\n").split("\n"), [AUTHOR, AUTHOR, "+0000", "+0000", f"bench: results of {folder.name}"])

    def test_a_file_that_changes_after_it_was_read(self):
        """@ac(WF-110:AC-01)  The committed bytes are the scanned ones."""
        w, folder = a_run(self)
        report = (folder / "report.md").read_bytes()
        w.tell({"git ls-remote": {"write": {str(folder / "report.md"): f"changed, in {HOME}\n"}}})
        code, _, err = commit(self, w, folder)
        self.assertEqual((code, err), (0, ""))
        self.assertNotEqual((folder / "report.md").read_bytes(), report, "the fake git changed nothing")
        self.assertEqual(tree(w.origin, branch_of(folder))[f"docs/benchmarks/{folder.name}/report.md"], report)


class ItsProcesses(unittest.TestCase):
    def test_no_credential_no_question_and_no_input(self):
        """@ac(WF-110:AC-01)"""
        w, folder = a_run(self)
        before = len(tool_records(w))
        code, _, err = commit(self, w, folder)
        self.assertEqual((code, err), (0, ""))
        made = tool_records(w)[before:]
        self.assertEqual({r["tool"] for r in made}, {"git", "gh"})
        self.assertEqual(len(calls(w, "git", "push")), 1)
        for r in made:
            self.assertEqual({r["vars"][k] for k in TOKENS}, {None}, r["argv"])
            self.assertEqual(r["prompt"], "0", r["argv"])
            if not {"hash-object", "update-index", "commit-tree"} & set(r["argv"]):  # these read what they are given
                self.assertEqual(r["stdin"], "/dev/null", r["argv"])

    def test_another_github_repository_in_the_environment(self):
        """@ac(WF-110:AC-01)  ``GH_REPO`` left in a shell would send the PR and the comment there."""
        w = commit_world(self)
        w.environ.update({"GH_REPO": "someone/else", "GH_HOST": "elsewhere.example"})
        code, _, err, _ = finished(self, w, "--pr", "5")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual([r["vars"][k] for r in tool_records(w, "gh") for k in ("GH_REPO", "GH_HOST")], [None] * 4)

    def test_no_process_gets_what_would_send_it_elsewhere(self):
        """@ac(WF-110:AC-01)"""
        w, folder = a_run(self)
        before = len(tool_records(w))
        code, _, err = commit(self, w, folder, environ={**w.environ, **dict.fromkeys(ELSEWHERE, "elsewhere")})
        self.assertEqual((code, err), (0, ""))
        made = tool_records(w)[before:]
        self.assertGreater(len(made), 8)
        for r in made:
            self.assertEqual([k for k in ELSEWHERE if r["vars"][k] is not None], [], r["argv"])

    def test_a_base_that_is_replaced_here(self):
        """@ac(WF-110:AC-01)  ``git replace`` shows other content for a commit: none of it goes out."""
        w, folder = a_run(self)
        git(w.repo, "fetch", "-q", str(w.origin), w.default)
        git(w.repo, "switch", "-q", "--detach", w.tip)
        (w.repo / "private.txt").write_text("not scanned\n")
        git(w.repo, "add", "private.txt")
        git(w.repo, "commit", "-qm", "only here")
        git(w.repo, "replace", w.tip, "HEAD")
        git(w.repo, "switch", "-q", "base")
        code, _, err = commit(self, w, folder)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(sorted(tree(w.origin, branch_of(folder))), [f"docs/benchmarks/{folder.name}/{n}" for n in ALWAYS])

    def test_a_gh_that_prints_nothing(self):
        """@ac(WF-110:AC-01)"""
        w, folder = a_run(self)
        w.tell({"gh pr create": {"exit": 0}})
        self.assertEqual(commit(self, w, folder), (0, "results: the PR is open\n", ""))

    def test_another_repository_in_the_environment(self):
        """@ac(WF-110:AC-01)  As when the command is started from a git hook."""
        w, folder = a_run(self)
        elsewhere = w.tmp / "elsewhere"
        subprocess.run(["git", "init", "-q", str(elsewhere)], check=True)
        env = {**w.environ, "GIT_DIR": str(elsewhere / ".git"), "GIT_WORK_TREE": str(elsewhere),
               "GIT_INDEX_FILE": str(elsewhere / "index"), "GIT_OBJECT_DIRECTORY": str(elsewhere / "objects")}
        code, _, err = commit(self, w, folder, environ=env)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(results_branches(w.origin), [branch_of(folder)])
        self.assertFalse((elsewhere / "index").exists() or (elsewhere / "objects").exists())


if __name__ == "__main__":
    unittest.main()
