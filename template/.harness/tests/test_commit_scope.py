import contextlib
import io
import json

from support import GitRepoCase

from commands.gates import commit
from core.tools import proc
from core.records import runs
from commands.gates import scopecheck
from core.records import signals
from core.records import state

REASON = "AC-01 needs the shared helper that the spec could not have foreseen"


class CommitCase(GitRepoCase):
    def setUp(self):
        super().setUp()
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])

    def commit(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = commit.main(self.cfg, list(argv))
        return code, out.getvalue(), err.getvalue()

    def head(self):
        return self.git("log", "-1", "--format=%s").strip()


class Refusals(CommitCase):
    def test_refuses_all_flag_empty_list_and_outside_repo(self):
        self.assertEqual(self.commit("T-1", "-am", "x", "--", "src/app/a.py")[0], 2)
        self.assertEqual(self.commit("T-1", "-m", "x", "--all", "--", "src/app/a.py")[0], 2)
        self.assertEqual(self.commit("T-1", "-m", "x", "--")[0], 2)
        self.assertEqual(self.commit("T-1", "-m", "x", "--", "/etc/hosts")[0], 2)

    def test_refuses_harness_foundation_evidence_and_out_of_scope(self):
        for path, fragment in [(".harness/config.toml", "harness or foundation"),
                               ("AGENTS.md", "harness or foundation"),
                               ("work/handoffs/core/T-1.md", "evidence file"),
                               ("src/other/x.py", "outside T-1 allowed_paths")]:
            with self.subTest(path=path):
                self.write(path, "x")
                code, _, err = self.commit("T-1", "-m", "x", "--", path)
                self.assertEqual(code, 2)
                self.assertIn(fragment, err)

    def test_refuses_without_state(self):
        code, _, err = self.commit("T-9", "-m", "x", "--", "src/app/a.py")
        self.assertEqual(code, 2)
        self.assertIn("no ticket state", err)


class Gates(CommitCase):
    def test_green_commits_only_the_listed_files(self):
        self.write("src/app/a.py", "ok\n")
        self.write("src/app/b.py", "staged but not listed\n")
        self.git("add", "src/app/b.py")
        code, out, err = self.commit("T-1", "-m", "feat: AC-01", "--", "src/app/a.py")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.head(), "feat: AC-01")
        self.assertEqual(self.git("show", "--name-only", "--format=", "HEAD").split(), ["src/app/a.py"])

    def test_a_removal_from_the_index_is_committed(self):
        # A tracked file that .gitignore now ignores: `git rm --cached` keeps it on disk, and
        # `git add` would refuse it as ignored. A file deleted from disk goes the same way.
        self.write("src/app/cache.pyc", "bytecode")
        self.write("src/app/old.py", "old\n")
        self.commit_all("tracked by mistake")
        ignore = self.root / ".gitignore"
        self.write(".gitignore", (ignore.read_text() if ignore.exists() else "") + "*.pyc\n")
        self.commit_all("ignore bytecode")
        self.git("rm", "-q", "--cached", "src/app/cache.pyc")
        (self.root / "src/app/old.py").unlink()
        code, out, err = self.commit("T-1", "-m", "fix: untrack", "--", "src/app/cache.pyc", "src/app/old.py")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(sorted(self.git("show", "--name-status", "--format=", "HEAD").split()),
                         sorted(["D", "src/app/cache.pyc", "D", "src/app/old.py"]))
        self.assertTrue((self.root / "src/app/cache.pyc").is_file())  # untracked, still on disk
        self.assertEqual(self.git("ls-files", "src/app/cache.pyc").strip(), "")

    def test_a_file_already_removed_with_git_rm_is_committed(self):
        self.write("src/app/old.py", "old\n")
        self.commit_all("base")
        self.git("rm", "-q", "src/app/old.py")  # gone from the index and the disk
        code, out, err = self.commit("T-1", "-m", "fix: drop old", "--", "src/app/old.py")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.git("show", "--name-status", "--format=", "HEAD").split(), ["D", "src/app/old.py"])

    def test_a_removal_with_other_staged_files_is_refused(self):
        self.write("src/app/old.py", "old\n")
        self.commit_all("base")
        self.git("rm", "-q", "--cached", "src/app/old.py")
        self.write("src/app/b.py", "staged but not listed\n")
        self.git("add", "src/app/b.py")
        code, out, err = self.commit("T-1", "-m", "fix", "--", "src/app/old.py")
        self.assertEqual(code, 2, out + err)
        self.assertIn("the index also holds src/app/b.py", err)

    def test_red_check_blocks_the_commit_and_emits_a_signal(self):
        self.write("src/app/a.py", "BAD\n")
        code, out, err = self.commit("T-1", "-m", "feat: AC-01", "--", "src/app/a.py")
        self.assertEqual(code, 1)
        self.assertIn("NOT COMMITTED", err)
        self.assertEqual(self.head(), "init")
        failures = [r for r in signals.load(self.cfg) if r["type"] == "gate_failure"]
        self.assertEqual(failures[-1]["detail"]["check"], "light[0]")

    def test_a_check_runs_under_a_running_marker_the_fleet_can_see(self):
        from unittest import mock

        seen = []
        real = proc.sh

        def sh(command, cwd, *args, **kwargs):
            seen.append([r["name"] for r in runs.alive(self.cfg)])
            return real(command, cwd, *args, **kwargs)

        self.write("src/app/a.py", "ok\n")
        with mock.patch.object(proc, "sh", side_effect=sh):
            self.commit("T-1", "-m", "x", "--", "src/app/a.py")
        self.assertIn(["commit:light[0]"], seen)
        self.assertEqual(runs.alive(self.cfg), [])

    def test_every_check_runs_even_after_a_red_one(self):
        self.write("src/app/a.py", "BAD\n")
        _, out, _ = self.commit("T-1", "-m", "x", "--", "src/app/a.py")
        self.assertIn("light[0]: rc=1", out)
        self.assertIn("typecheck[0]: rc=0", out)

    def test_when_filter_and_cold_flag(self):
        self.write("src/app/data.txt", "x\n")
        _, out, _ = self.commit("T-1", "-m", "x", "--", "src/app/data.txt")
        self.assertNotIn("typecheck[0]", out)
        self.write("src/app/a.py", "ok\n")
        self.commit("T-1", "-m", "y", "--cold", "--", "src/app/a.py")
        self.assertIn("--cold", (self.root / ".harness/run/typed.log").read_text())


class ScopeCheck(CommitCase):
    def check(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = scopecheck.main(self.cfg, ["T-1", "--base", "main"])
        text = out.getvalue()
        return code, json.loads(text[: text.rindex("}") + 1])

    def test_the_base_is_origins_default_branch_when_this_checkout_has_it(self):
        self.assertEqual(proc.default_base(self.cfg), "main")
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.assertEqual(proc.default_base(self.cfg), "origin/main")

    def commit_all(self, message="wip"):
        # `h state init` already wrote a phase record to the store: a real run never commits it
        # on the branch (h commit names its files), so neither does this helper.
        self.git("add", "-A", "--", ".", ":(exclude)work/signals")
        self.git("commit", "-qm", message)

    def test_in_scope_branch_passes(self):
        self.write("src/app/a.py", "x")
        self.commit_all()
        code, result = self.check()
        self.assertEqual(code, 0, result)
        self.assertTrue(state.read(self.cfg, "T-1")["gates"]["G0-scope"]["ok"])

    def test_bash_write_outside_scope_is_caught_and_signalled(self):
        self.write("src/app/a.py", "x")
        self.write("config/settings.ini", "sed -i wrote this")
        self.commit_all()
        code, result = self.check()
        self.assertEqual(code, 1)
        self.assertEqual(result["violations"], [{"path": "config/settings.ini", "reason": "out_of_scope"}])
        escapes = [r for r in signals.load(self.cfg) if r["type"] == "scope_escape"]
        self.assertEqual(escapes[-1]["detail"]["path"], "config/settings.ini")

    def test_denied_paths_fail_even_if_amended_by_hand(self):
        self.write("scripts/check.sh", "x")
        self.commit_all()
        code, result = self.check()
        self.assertEqual(result["violations"][0]["reason"], "denied")

    def test_amendment_passes(self):
        state.amend(self.cfg, "T-1", "src/shared/*.py", REASON)
        self.write("src/shared/h.py", "x")
        self.git("add", "src/shared/h.py")  # never the signal store
        self.git("commit", "-qm", "wip")
        self.assertEqual(self.check()[0], 0)

    def test_an_evidence_file_on_the_branch_fails(self):
        """`h commit` refuses evidence; a hand commit that slips one onto the branch is caught here."""
        self.write("src/app/a.py", "x")
        self.write("work/handoffs/core/T-1.md", "x")
        self.git("add", "src/app/a.py", "work/handoffs/core/T-1.md")
        self.git("commit", "-qm", "wip")
        code, result = self.check()
        self.assertEqual(code, 1)
        self.assertEqual(result["violations"], [{"path": "work/handoffs/core/T-1.md", "reason": "evidence",
                                                 "matched": "work/handoffs/**"}])

    def test_committing_the_signal_store_on_the_branch_is_denied(self):
        state.amend(self.cfg, "T-1", "src/shared/*.py", REASON)  # writes work/signals/
        self.git("add", "-A")
        self.git("commit", "-qm", "wip")
        code, result = self.check()
        self.assertEqual(code, 1)
        self.assertEqual(result["violations"][0]["path"], "work/signals/signals.jsonl")

    def test_uncommitted_changes_are_not_part_of_the_pr(self):
        self.write("src/app/a.py", "x")
        self.commit_all()
        self.write("elsewhere.txt", "not committed")
        self.assertEqual(self.check()[0], 0)
