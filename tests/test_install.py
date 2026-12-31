"""install.py: copies the template into a git repo, never overwrites, and leaves a working harness.

Run from the repository root: ``python3 -m unittest discover -s tests``.
"""

import contextlib
import fnmatch
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import install  # noqa: E402

GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


class InstallCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name) / "acme-api"
        self.target.mkdir()
        empty = Path(tmp.name) / "gitconfig"
        empty.write_text("")
        self.env = {**os.environ, **GIT_ENV, "GIT_CONFIG_GLOBAL": str(empty)}
        self._saved = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        self.addCleanup(self._restore)
        self.git("init", "-q", "-b", "trunk")

    def _restore(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.target), *args], capture_output=True, text=True, check=True)

    def run_install(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = install.main([str(self.target), *argv])
        return code, out.getvalue()

    def h(self, *args):
        return subprocess.run([sys.executable, ".harness/bin/h", *args], cwd=self.target, capture_output=True,
                              text=True, check=False)


class FreshInstall(InstallCase):
    def test_installs_a_working_harness(self):
        code, out = self.run_install("--ci", "github")
        self.assertEqual(code, 0, out)
        self.assertIn("h config: ok", out)
        self.assertTrue(os.access(self.target / ".harness/bin/h", os.X_OK))
        self.assertTrue((self.target / "work/signals/.gitkeep").is_file())
        self.assertFalse((self.target / "README.md").exists(), "template/README.md describes the template")
        self.assertFalse(list(self.target.rglob("__pycache__")))
        config = (self.target / ".harness/config.toml").read_text()
        self.assertIn('name           = "acme-api"', config)
        self.assertIn('default_branch = "trunk"', config)
        self.assertIn("branches: [trunk]", (self.target / install.CI_TARGET).read_text())
        self.assertEqual(self.h("render", "--check").returncode, 0)

    def test_the_installed_selftest_passes(self):
        self.run_install("--ci", "none")
        res = self.h("selftest", "-q")
        self.assertEqual(res.returncode, 0, res.stderr[-2000:])

    def test_gitignore_keeps_runtime_state_out_and_signals_in(self):
        (self.target / ".gitignore").write_text("node_modules/")
        self.run_install("--ci", "none")
        text = (self.target / ".gitignore").read_text()
        self.assertTrue(text.startswith("node_modules/\n"))
        self.assertIn(".harness/run/\n", text)
        (self.target / ".harness/run").mkdir(exist_ok=True)
        (self.target / ".harness/run/active").write_text("T-1")
        (self.target / "work/signals/signals.jsonl").write_text("{}\n")
        ignored = subprocess.run(["git", "-C", str(self.target), "check-ignore", "-q", ".harness/run/active"])
        self.assertEqual(ignored.returncode, 0)
        tracked = subprocess.run(["git", "-C", str(self.target), "check-ignore", "-q",
                                  "work/signals/signals.jsonl"])
        self.assertEqual(tracked.returncode, 1)
        drafts = subprocess.run(["git", "-C", str(self.target), "check-ignore", "-q", "work/drafts/AGENTS.md"])
        self.assertEqual(drafts.returncode, 0)

    def test_the_signal_store_merges_by_union(self):
        self.run_install("--ci", "none")
        res = subprocess.run(["git", "-C", str(self.target), "check-attr", "merge", "work/signals/signals.jsonl"],
                             capture_output=True, text=True)
        self.assertIn("merge: union", res.stdout)

    def test_two_branches_appending_comments_merge_by_union(self):
        self.run_install("--ci", "none")
        git = lambda *a: subprocess.run(["git", "-C", str(self.target), *a], check=True, capture_output=True,  # noqa: E731
                                        text=True, env=self.env)
        comments = self.target / "work/tickets/comments/T-4.md"
        comments.parent.mkdir(parents=True)
        comments.write_text("# Comments on T-4\n")
        git("add", "-A")
        git("commit", "-qm", "install")
        git("branch", "one")
        git("branch", "two")
        for branch, line in (("one", "- from T-1: seen again\n"), ("two", "- from T-2: seen too\n")):
            git("switch", "-q", branch)
            comments.write_text(comments.read_text() + line)
            git("commit", "-qam", f"comment from {branch}")
        git("switch", "-q", "one")
        git("merge", "-q", "--no-edit", "two")
        text = comments.read_text()
        self.assertIn("from T-1", text)
        self.assertIn("from T-2", text)

    def test_rerun_is_a_no_op(self):
        self.run_install("--ci", "github")
        before = (self.target / ".gitignore").read_text()
        code, out = self.run_install("--ci", "github")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to do", out)
        self.assertEqual((self.target / ".gitignore").read_text(), before)

    def test_dry_run_writes_nothing(self):
        code, out = self.run_install("--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("would add .harness/bin/h", out)
        self.assertEqual(sorted(p.name for p in self.target.iterdir()), [".git"])

    def test_own_config_is_installed_verbatim(self):
        mine = self.target.parent / "mine.toml"
        mine.write_text((install.TEMPLATE / ".harness/config.toml").read_text().replace('"example"', '"mine"'))
        self.run_install("--config", str(mine), "--ci", "none")
        self.assertEqual((self.target / ".harness/config.toml").read_text(), mine.read_text())


class Conflicts(InstallCase):
    def setUp(self):
        super().setUp()
        (self.target / "AGENTS.md").write_text("# ours\n")

    def test_a_conflict_writes_nothing(self):
        code, out = self.run_install()
        self.assertEqual(code, 1)
        self.assertIn("conflict AGENTS.md", out)
        self.assertFalse((self.target / ".harness").exists())
        self.assertFalse((self.target / ".gitignore").exists())
        self.assertFalse((self.target / ".gitattributes").exists())

    def test_skip_existing_keeps_ours_and_installs_the_rest(self):
        code, out = self.run_install("--skip-existing", "--ci", "none")
        self.assertEqual(code, 0, out)
        self.assertEqual((self.target / "AGENTS.md").read_text(), "# ours\n")
        self.assertTrue((self.target / ".harness/bin/h").is_file())
        self.assertIn("Reconcile the kept files with the template: AGENTS.md", out)

    def test_settings_json_conflict_explains_the_local_file(self):
        (self.target / ".claude").mkdir()
        (self.target / ".claude/settings.json").write_text("{}")
        code, out = self.run_install()
        self.assertEqual(code, 1)
        self.assertIn("settings.local.json", out)


class Targets(InstallCase):
    def test_refuses_what_is_not_a_repo_root(self):
        sub = self.target / "sub"
        sub.mkdir()
        not_git = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(not_git))
        for name, path in {"subdirectory": sub, "not git": not_git, "missing": self.target / "nope",
                           "the source repo": ROOT}.items():
            with self.subTest(name):
                code, _ = self.run_install_at(path)
                self.assertEqual(code, 2)

    def run_install_at(self, path):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return install.main([str(path)]), out.getvalue()

    def test_ci_auto_follows_the_forge(self):
        code, out = self.run_install()
        self.assertFalse((self.target / install.CI_TARGET).exists())
        self.assertIn("Add to your CI", out)
        other = self.target.parent / "gh"
        other.mkdir()
        subprocess.run(["git", "init", "-q", str(other)], check=True)
        subprocess.run(["git", "-C", str(other), "remote", "add", "origin", "git@github.com:o/r.git"], check=True)
        self.assertEqual(self.run_install_at(other)[0], 0)
        self.assertTrue((other / install.CI_TARGET).is_file())

    def test_tracked_files_the_ignore_block_now_ignores_are_reported(self):
        cache = self.target / "src/__pycache__/m.cpython-312.pyc"
        cache.parent.mkdir(parents=True)
        cache.write_bytes(b"x")
        subprocess.run(["git", "add", "-f", str(cache)], cwd=self.target, check=True, env={**os.environ, **GIT_ENV})
        subprocess.run(["git", "commit", "-qm", "oops"], cwd=self.target, check=True, env={**os.environ, **GIT_ENV})
        (self.target / ".gitignore").write_text("__pycache__/\n")
        code, out = self.run_install("--ci", "none")
        self.assertEqual(code, 0, out)
        self.assertIn("1 tracked file(s) are ignored by .gitignore", out)
        self.assertIn("src/__pycache__/m.cpython-312.pyc", out)
        self.assertTrue(cache.is_file())  # reported, never changed

    def test_every_example_config_passes_h_config(self):
        for example in sorted((ROOT / "examples" / "stacks").glob("*/config.toml")):
            with self.subTest(example.parent.name):
                code, out = self.run_install("--config", str(example), "--ci", "none")
                self.assertEqual(code, 0, out)
                self.assertEqual(self.h("config").returncode, 0)
                (self.target / ".harness/config.toml").unlink()


OLD_SHIM = """import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / ".harness" / "bin"))
try:
    import guard
except Exception as exc:
    print(f"BLOCKED — the harness guard cannot load ({exc}).", file=sys.stderr)
    sys.exit(2)
sys.exit(guard.main())
"""


class Upgrade(InstallCase):
    """An install from before ADR-0006: flat modules in .harness/bin/ and shims that import them."""

    def setUp(self):
        super().setUp()
        code, out = self.run_install("--ci", "none")
        self.assertEqual(code, 0, out)
        bin_ = self.target / ".harness/bin"
        for name in install.LEGACY_FLAT:
            (bin_ / f"{name}.py").write_text(f"# the flat {name} module\n")
        (self.target / ".claude/hooks/pretooluse.py").write_text(OLD_SHIM)
        (self.target / "AGENTS.md").write_text("# our project\n")
        self.commit("old install")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def guard(self):
        write = {"file_path": str(self.target / "src/a.py"), "content": "x"}
        call = {"tool_name": "Write", "tool_input": write,
                "session_id": "s", "cwd": str(self.target)}
        return subprocess.run([sys.executable, ".claude/hooks/pretooluse.py"], cwd=self.target, text=True,
                              input=__import__("json").dumps(call), capture_output=True, check=False)

    def test_the_old_shim_fails_closed_once_the_flat_guard_is_gone(self):
        (self.target / ".harness/bin/guard.py").unlink()
        res = self.guard()
        self.assertEqual(res.returncode, 2)
        self.assertIn("cannot load", res.stderr)

    def test_upgrade_leaves_no_flat_module_a_working_guard_and_the_project_files(self):
        code, out = self.run_install("--upgrade", "--ci", "none")
        self.assertEqual(code, 0, out)
        bin_ = self.target / ".harness/bin"
        self.assertEqual(sorted(p.name for p in bin_.glob("*.py")), [])
        self.assertIn("delete .harness/bin/guard.py", out)
        self.assertIn("replace .claude/hooks/pretooluse.py", out)
        self.assertEqual((self.target / ".claude/hooks/pretooluse.py").read_bytes(),
                         (install.TEMPLATE / ".claude/hooks/pretooluse.py").read_bytes())
        self.assertEqual((self.target / "AGENTS.md").read_text(), "# our project\n")
        self.assertIn("keep AGENTS.md", out)
        self.assertIn("h config: ok", out)
        self.assertIn("h selftest: ok", out)
        res = self.guard()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.commit("upgrade")
        code, out = self.run_install("--upgrade", "--ci", "none", "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("0 to replace, 0 to delete", out)

    def test_dry_run_lists_the_upgrade_and_writes_nothing(self):
        code, out = self.run_install("--upgrade", "--ci", "none", "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("would delete .harness/bin/state.py", out)
        self.assertIn("would replace .claude/hooks/pretooluse.py", out)
        self.assertIn(f"{len(install.LEGACY_FLAT)} to delete", out)
        self.assertEqual(self.git("status", "--porcelain").stdout, "")

    def test_refuses_uncommitted_changes_in_harness_paths(self):
        (self.target / ".harness/bin/guard.py").write_text("# edited by hand\n")
        code, out = self.run_install("--upgrade", "--ci", "none")
        self.assertEqual(code, 1)
        self.assertIn("uncommitted changes in harness-owned paths", out)
        self.assertIn(".harness/bin/guard.py", out)
        self.assertTrue((self.target / ".harness/bin/state.py").is_file())

    def test_refuses_while_a_ticket_is_armed(self):
        state = self.target / ".harness/run/state/T-7.json"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text('{"ticket": "T-7", "status": "in_progress"}')
        code, out = self.run_install("--upgrade", "--ci", "none")
        self.assertEqual(code, 1)
        self.assertIn("ticket T-7 is armed (in_progress)", out)
        self.assertTrue((self.target / ".harness/bin/state.py").is_file())
        state.write_text('{"ticket": "T-7", "status": "done"}')
        self.assertEqual(install.upgrade_blockers(self.target), [])

    def test_only_harness_paths_are_owned(self):
        for rel in (".harness/bin/h", ".harness/bin/core/records/state.py", ".harness/tests/test_guard.py",
                    ".claude/hooks/pretooluse.py"):
            self.assertTrue(install.owned(rel), rel)
        for rel in (".harness/config.toml", ".harness/checklists/review-focus.md", "AGENTS.md",
                    ".claude/settings.json", ".claude/hooks/lib/x.py", ".claude/hooks/notes.md"):
            self.assertFalse(install.owned(rel), rel)

    def test_legacy_list_names_no_module_of_today(self):
        bin_ = install.TEMPLATE / ".harness/bin"
        self.assertEqual(len(install.LEGACY_FLAT), 44)
        self.assertEqual(list(bin_.glob("*.py")), [], "bin/ keeps only h at its root")
        moved = {p.stem for p in bin_.rglob("*.py")
                 if p.name != "__init__.py" and "__pycache__" not in p.parts}
        self.assertEqual(set(install.LEGACY_FLAT), moved)


class InstallTable(unittest.TestCase):
    """docs/architecture-allocation.md's install table covers what install.py writes and owns."""

    DOC = ROOT / "docs" / "architecture-allocation.md"

    def rows(self):
        section = self.DOC.read_text().split("## Install", 1)[1].split("\n## ", 1)[0]
        rows = {}
        for line in section.splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if line.startswith("| `") and len(cells) == 5:
                rows[cells[0].strip("`")] = cells[2]
        return rows

    @staticmethod
    def covers(pattern, path):
        if pattern.endswith("/"):
            return path.startswith(pattern)
        if "*" in pattern:
            return fnmatch.fnmatch(path, pattern)
        return path == pattern

    def row_of(self, rows, path):
        matches = [pattern for pattern in rows if self.covers(pattern, path)]
        return max(matches, key=len) if matches else None

    def test_every_installed_path_has_a_row_with_its_owner(self):
        rows = self.rows()
        installed = [rel.as_posix() for rel in install.template_files()]
        installed += [install.CI_TARGET, ".gitignore", ".gitattributes", install.STAMP]
        for path in installed:
            with self.subTest(path):
                row = self.row_of(rows, path)
                self.assertIsNotNone(row, f"{path} is installed but no row of the install table covers it")
                owned = install.owned(path)
                self.assertEqual(rows[row] == "harness", owned,
                                 f"{path}: the row {row!r} says {rows[row]!r}; install.owned says {owned}")

    def test_every_harness_owned_path_is_a_row(self):
        rows = self.rows()
        for pattern in [*install.HARNESS_OWNED, install.HOOKS_DIR + "*.py"]:
            with self.subTest(pattern):
                self.assertEqual(rows.get(pattern), "harness", f"{pattern} is harness-owned in install.py")
        self.assertEqual(sorted(p for p, owner in rows.items() if owner == "harness"),
                         sorted([*install.HARNESS_OWNED, install.HOOKS_DIR + "*.py"]))


if __name__ == "__main__":
    unittest.main()
