import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from support import RepoCase

from commands.hooks import guard
from core.tools import globs
from core.rules import scope
from core.records import state
from commands.review import status as status_mod


class Globs(unittest.TestCase):
    CASES = [
        ("src/conftest.py", "src/conftest.py", True),
        ("src/conftest.py", "src/conftest.pyc", False),
        ("src/tests/fixtures/*.py", "src/tests/fixtures/db.py", True),
        # the bug a naive fnmatch would have: * must not cross a separator
        ("src/tests/fixtures/*.py", "src/tests/fixtures/deep/db.py", False),
        ("docs/adr/**", "docs/adr/0001-layout.md", True),
        ("docs/adr/**", "docs/adr/nested/x.md", True),
        ("docs/adr/**", "docs/architecture/x.md", False),
        # a leading **/ also matches zero directories
        ("**/migrations/*.py", "src/apps/a/migrations/0002.py", True),
        ("**/migrations/*.py", "migrations/0001.py", True),
        ("src/apps/a/", "src/apps/a/services.py", True),
        ("src/apps/a/", "src/apps/ab/services.py", False),
    ]

    def test_glob_matching_is_path_precise(self):
        for pattern, path, expected in self.CASES:
            with self.subTest(pattern=pattern, path=path):
                self.assertIs(bool(globs.glob_to_re(pattern).match(path)), expected)


class GuardCase(RepoCase):
    def setUp(self):
        super().setUp()
        self.scratch = Path(tempfile.mkdtemp(prefix="scratch-base-")).resolve()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.scratch, ignore_errors=True))
        self._saved = guard.SCRATCH_BASE
        guard.SCRATCH_BASE = self.scratch
        self.addCleanup(setattr, guard, "SCRATCH_BASE", self._saved)

    def arm(self, status="in_progress", **kw):
        st = state.init(self.cfg, "T-1", "core", kw.get("paths", ["src/app/**"]), ["AC-01"])
        if status == "in_review":
            self.pass_audit()
            status_mod.set_status(self.cfg, "T-1", "in_review")
        if status == "paused":
            status_mod.set_status(self.cfg, "T-1", "paused")
        return state.read(self.cfg, "T-1") if status != "in_progress" else st

    def write_call(self, path, tool="Write", **extra):
        return {"tool_name": tool, "tool_input": {"file_path": str(path)}, **extra}

    def decide(self, payload, st):
        return guard.decide(payload, self.cfg, st)


class Unarmed(GuardCase):
    def test_no_state_means_no_enforcement(self):
        self.assertEqual(self.decide(self.write_call("src/other/x.py"), None)[0], 0)

    def test_project_foundation_is_guarded_without_a_ticket(self):
        for path in ["AGENTS.md", "CLAUDE.md", "pyproject.toml", "docs/adr/0001.md"]:
            with self.subTest(path=path):
                code, msg = self.decide(self.write_call(path), None)
                self.assertEqual(code, 2)
                self.assertIn("foundation", msg)

    def test_harness_files_are_editable_outside_a_run(self):
        self.assertEqual(self.decide(self.write_call(".harness/bin/commands/hooks/guard.py"), None)[0], 0)

    def test_missing_file_path_outside_a_run_does_not_block(self):
        self.assertEqual(self.decide({"tool_name": "Write", "tool_input": {}}, None)[0], 0)

    def test_paused_ticket_disarms_the_guard(self):
        st = self.arm("paused")
        self.assertEqual(self.decide(self.write_call("src/other/x.py"), st)[0], 0)

    def test_non_write_tool_is_ignored(self):
        st = self.arm()
        self.assertEqual(self.decide({"tool_name": "Read", "tool_input": {"file_path": "AGENTS.md"}}, st)[0], 0)

    def test_outside_repo_write_outside_a_run_is_untouched(self):
        self.assertEqual(self.decide(self.write_call("/etc/elsewhere.txt"), None)[0], 0)


class Armed(GuardCase):
    def test_in_scope_path_is_allowed(self):
        self.assertEqual(self.decide(self.write_call("src/app/x.py"), self.arm())[0], 0)

    def test_out_of_scope_path_is_blocked_with_an_actionable_message(self):
        code, msg = self.decide(self.write_call("src/other/x.py"), self.arm())
        self.assertEqual(code, 2)
        self.assertIn("outside T-1 allowed_paths", msg)
        self.assertIn("h state amend T-1", msg)
        self.assertIn("Amendments used: 0/3", msg)

    def test_recorded_amendment_widens_scope(self):
        self.arm()
        state.amend(self.cfg, "T-1", "src/other/x.py", "AC-01 needs the shared helper the spec could not foresee")
        st = state.read(self.cfg, "T-1")
        self.assertEqual(self.decide(self.write_call("src/other/x.py"), st)[0], 0)

    def test_handoff_writes_are_always_allowed(self):
        self.assertEqual(self.decide(self.write_call("work/handoffs/core/T-1-x.md"), self.arm())[0], 0)

    def test_harness_and_foundation_paths_are_blocked(self):
        st = self.arm()
        for path in [".harness/bin/commands/hooks/guard.py", ".harness/config.toml", ".harness/run/state/T-1.json",
                     ".claude/settings.json", ".claude/commands/ticket-run.md", "work/signals/signals.jsonl",
                     ".github/workflows/ci.yml", "scripts/check.sh", "AGENTS.md", "docs/adr/0002.md"]:
            with self.subTest(path=path):
                self.assertEqual(self.decide(self.write_call(path), st)[0], 2)

    def test_deny_wins_over_an_allowed_path_written_into_state_by_hand(self):
        st = self.arm()
        st["allowed_paths"].append("scripts/**")
        st["amendments"].append({"glob": ".harness/**"})
        self.assertEqual(self.decide(self.write_call("scripts/check.sh"), st)[0], 2)
        self.assertEqual(self.decide(self.write_call(".harness/bin/h"), st)[0], 2)

    def test_traversal_outside_the_repo_is_blocked(self):
        code, msg = self.decide(self.write_call(str(self.root / "src/app/../../../../etc/x")), self.arm())
        self.assertEqual(code, 2)
        self.assertIn("outside the repository", msg)

    def test_missing_file_path_fails_closed(self):
        code, _ = self.decide({"tool_name": "Edit", "tool_input": {}}, self.arm())
        self.assertEqual(code, 2)

    def test_relative_path_is_resolved_against_the_repo_root(self):
        self.assertEqual(self.decide(self.write_call("src/app/rel.py"), self.arm())[0], 0)
        self.assertEqual(self.decide(self.write_call(self.root / "src/app/abs.py"), self.arm())[0], 0)

    def test_block_message_names_the_agent(self):
        st = self.arm()
        _, msg = self.decide(self.write_call("src/z.py", agent_type="tdd-reviewer"), st)
        self.assertIn("tdd-reviewer via Write", msg)
        _, msg = self.decide(self.write_call("src/z.py", agent_type="", agent_id="a1b2"), st)
        self.assertIn("a1b2 via Write", msg)

    def test_in_review_keeps_the_guard_armed(self):
        st = self.arm("in_review")
        self.assertEqual(self.decide(self.write_call("src/other/x.py"), st)[0], 2)
        self.assertEqual(self.decide(self.write_call("src/app/x.py"), st)[0], 0)


class Scratchpad(GuardCase):
    def pad(self, session="sess-1", rest="notes.md"):
        path = self.scratch / "proj" / session / "scratchpad" / rest
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def test_own_session_scratchpad_is_writable(self):
        st = self.arm()
        self.assertEqual(self.decide(self.write_call(self.pad(), session_id="sess-1"), st)[0], 0)
        self.assertEqual(self.decide(self.write_call(self.pad(rest="a/b/c.md"), session_id="sess-1"), st)[0], 0)

    def test_another_sessions_scratchpad_is_blocked(self):
        st = self.arm()
        self.assertEqual(self.decide(self.write_call(self.pad("other"), session_id="sess-1"), st)[0], 2)

    def test_malformed_or_missing_session_id_is_blocked(self):
        st = self.arm()
        for bad in ["", "..", "a/b", "."]:
            with self.subTest(session=bad):
                self.assertEqual(self.decide(self.write_call(self.pad(), session_id=bad), st)[0], 2)

    def test_traversal_out_of_the_scratchpad_is_blocked(self):
        st = self.arm()
        escape = self.scratch / "proj" / "sess-1" / "scratchpad" / ".." / ".." / "x.md"
        self.assertEqual(self.decide(self.write_call(escape, session_id="sess-1"), st)[0], 2)

    def test_symlink_into_the_repo_gets_the_normal_scope_check(self):
        st = self.arm()
        link = self.pad(rest="link")
        os.symlink(self.root / "src", link)
        self.assertEqual(self.decide(self.write_call(link / "other.py", session_id="sess-1"), st)[0], 2)

    def test_memory_directory_is_blocked_and_points_at_the_memory_queue(self):
        st = self.arm()
        mem = self.scratch / "home" / ".claude" / "projects" / "p" / "memory" / "x.md"
        code, msg = self.decide(self.write_call(mem), st)
        self.assertEqual(code, 2)
        self.assertIn("Memory queue", msg)
        self.assertNotIn("Bash", msg)
        self.assertEqual(guard.block_detail(self.write_call(mem), self.cfg, st)[1], "outside_repo")


RAW_COMMITS = [
    "git commit -m x",
    "git commit --amend --no-edit",
    "git -c core.hooksPath=/dev/null commit -m x",
    "git -C src commit -qam x",
    "cd src && ruff check . ; git commit -m 'AC-01'",
    "for f in a b; do lint $f; done; git commit -m x",
    "make lint | tail -3 && git commit -m x",
    "GIT_AUTHOR_NAME=x git commit -m y",
    "git --no-pager commit -m x",
]
NOT_COMMITS = [
    "python3 .harness/bin/h commit T-1 -m 'feat: AC-01' -- src/app/x.py",
    "git log --oneline -3",
    "git log --grep commit",
    "git status && git diff --stat",
    "git show HEAD --stat",
    "gh pr view --json commits",
]


class CommitGuard(GuardCase):
    def bash(self, command):
        return {"tool_name": "Bash", "tool_input": {"command": command}}

    def test_raw_git_commit_is_refused_while_armed_and_in_review(self):
        for status in ("in_progress", "in_review"):
            st = self.arm(status)
            for command in RAW_COMMITS:
                with self.subTest(status=status, command=command):
                    code, msg = self.decide(self.bash(command), st)
                    self.assertEqual(code, 2)
                    self.assertIn("h commit T-1", msg)

    def test_raw_git_commit_is_allowed_outside_a_run(self):
        for command in RAW_COMMITS:
            with self.subTest(command=command):
                self.assertEqual(self.decide(self.bash(command), None)[0], 0)

    def test_non_commit_bash_is_allowed_while_armed(self):
        st = self.arm()
        for command in NOT_COMMITS:
            with self.subTest(command=command):
                self.assertEqual(self.decide(self.bash(command), st)[0], 0)

    def test_a_raw_commit_block_records_why_without_the_command_text(self):
        """The guard still blocks every shape; the record only says which kind it was."""
        st = self.arm()
        cases = {
            "git commit -m x": "raw_commit:plain",
            "GIT_AUTHOR_NAME=x git commit -m y": "raw_commit:plain",
            "git commit --amend --no-edit": "raw_commit:amend",
            "git rebase -i HEAD~2 -x 'git commit --amend --no-edit'": "raw_commit:amend",
            "grep -rn 'git commit' docs/": "raw_commit:quoted",
            'h review arbitrate T-1 --question "why does git commit fail?"': "raw_commit:quoted",
            "cat > q.md <<'EOF'\nThe guard refuses\ngit commit -m x here\nEOF": "raw_commit:quoted",
        }
        for command, reason in cases.items():
            with self.subTest(command=command):
                code, msg = self.decide(self.bash(command), st)
                self.assertEqual(code, 2)
                self.assertEqual(guard.block_detail(self.bash(command), self.cfg, st), ("<git commit>", reason))

    def test_the_block_message_says_how_to_pass_the_phrase_as_text(self):
        code, msg = self.decide(self.bash("grep 'git commit' x"), self.arm())
        self.assertEqual(code, 2)
        self.assertIn("stdin", msg)


class Main(GuardCase):
    """The I/O shell: config loading, state loading, fail-closed paths, block signals."""

    def run_main(self, payload):
        payload.setdefault("cwd", str(self.root))
        with contextlib.redirect_stderr(io.StringIO()):
            return guard.main(io.StringIO(json.dumps(payload)))

    def test_block_is_recorded_as_a_signal(self):
        self.arm()
        from core.records import signals

        self.assertEqual(self.run_main(self.write_call("src/other/x.py")), 2)
        blocks = [r for r in signals.load(self.cfg) if r["type"] == "scope_block"]
        self.assertEqual(blocks[-1]["detail"]["path"], "src/other/x.py")
        self.assertEqual(blocks[-1]["detail"]["reason"], "out_of_scope")

    def test_amending_resolves_the_matching_block(self):
        from core.records import signals

        self.arm()
        self.run_main(self.write_call("src/other/x.py"))
        state.amend(self.cfg, "T-1", "src/other/*.py", "AC-01 needs the shared helper the spec could not foresee")
        blocks = [r for r in signals.load(self.cfg) if r["type"] == "scope_block"]
        self.assertEqual(blocks[-1]["resolved"], "amended")

    def test_unreadable_state_blocks(self):
        self.arm()
        (self.cfg.state_dir / "T-1.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(self.run_main(self.write_call("src/app/x.py")), 2)

    def test_broken_config_blocks_writes_except_to_the_config(self):
        self.write(".harness/config.toml", "[project\n")
        self.assertEqual(self.run_main(self.write_call("src/app/x.py")), 2)
        self.assertEqual(self.run_main(self.write_call(".harness/config.toml")), 0)
        self.assertEqual(self.run_main({"tool_name": "Bash", "tool_input": {"command": "ls"}}), 0)

    def test_garbage_payload_does_not_block(self):
        self.assertEqual(guard.main(io.StringIO("not json")), 0)
