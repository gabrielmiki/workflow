import contextlib
import datetime
import io
import json
import os
import shlex
import shutil
import sys
import tempfile
from unittest import mock

from support import GitRepoCase, RepoCase

from core.tools import clock
from commands.many import configcmd
from core.records import handoff as handoff_mod
from commands.run import preflight
from commands.run import render
from core.ports import sessions
from core.records import signals
from core.records import state
from commands.review import verdict

HANDOFF = "# T-1\n\n## Consumer Summary\n- x\n\n## Post-mortem\n- lessons\n"
V1 = {"verdict": "PASS", "findings": []}
V2 = {"verdict": "FAIL", "findings": [{"file": "a.py:3", "issue": "x"}]}


def run_preflight(cfg):
    """Preflight with the section errors its callers collect (``configcmd.section_errors``)."""
    return preflight.run(cfg, configcmd.section_errors(cfg))


def assistant(text=None, handback=None):
    content = []
    if text is not None:
        content.append({"type": "text", "text": text})
    if handback is not None:
        content.append({"type": "tool_use", "name": verdict.HANDBACK_TOOL, "input": {"message": handback}})
    return {"type": "assistant", "message": {"content": content}}


class Extraction(RepoCase):
    def test_whole_message_fenced_and_largest_object(self):
        self.assertEqual(verdict.extract_verdict(json.dumps(V1)), V1)
        self.assertEqual(verdict.extract_verdict(f"Done.\n```json\n{json.dumps(V2)}\n```\nRelevant files: x"), V2)
        text = f'prefix {{"a": 1}} {json.dumps(V1)} and {json.dumps(V2)}'
        self.assertEqual(verdict.extract_verdict(text), V2)

    def test_brace_inside_a_string_does_not_break_decoding(self):
        obj = {"verdict": "FAIL", "probe": "'{not json'"}
        self.assertEqual(verdict.extract_verdict("see: " + json.dumps(obj)), obj)

    def test_non_verdict_json_is_ignored(self):
        self.assertIsNone(verdict.extract_verdict('{"files": ["a", "b"]}'))
        self.assertIsNone(verdict.extract_verdict(""))

    def test_only_the_newest_handback_counts(self):
        path = self.write("t/agent-1.jsonl", "\n".join(json.dumps(e) for e in [
            assistant(handback=json.dumps(V1)), assistant(handback="no json here")]))
        self.assertIsNone(verdict.verdict_from_transcript(str(path)))
        path.write_text("\n".join(json.dumps(e) for e in [
            assistant(handback=json.dumps(V1)), assistant(handback=json.dumps(V2))]))
        self.assertEqual(verdict.verdict_from_transcript(str(path)), V2)

    def test_without_handback_text_is_scanned_newest_first(self):
        path = self.write("t/agent-1.jsonl", "\n".join(json.dumps(e) for e in [
            assistant(text=json.dumps(V1)), assistant(text=json.dumps(V2)), assistant(text="epilogue")]))
        self.assertEqual(verdict.verdict_from_transcript(str(path)), V2)


class Filing(RepoCase):
    def setUp(self):
        super().setUp()
        self.handoff = self.write("work/handoffs/core/T-1-x.md", HANDOFF)
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"], handoff="work/handoffs/core/T-1-x.md")
        state.set_phase(self.cfg, "T-1", "plan")

    def test_file_inserts_before_post_mortem_and_records_state(self):
        result = verdict.file_verdict(self.cfg, "T-1", "tdd-reviewer", V1)
        self.assertEqual(result["handoff"], "inserted")
        body = self.handoff.read_text()
        self.assertLess(body.index("## Agent Outputs"), body.index("## Post-mortem"))
        self.assertIn(f"agent-json:{result['hash']}", body)
        entry = state.read(self.cfg, "T-1")["verdicts"][0]
        self.assertEqual((entry["agent"], entry["phase"], entry["verdict"]), ("tdd-reviewer", "plan", "PASS"))

    def test_a_verdict_after_an_amendment_lands_in_agent_outputs(self):
        state.amend(self.cfg, "T-1", "src/lib/**", "AC-01 needs the shared limit in src/lib, unknown at planning")
        result = verdict.file_verdict(self.cfg, "T-1", "tdd-reviewer", V1)
        outputs = "\n".join(handoff_mod.sections(self.handoff, ("Agent Outputs",)))
        amendments = "\n".join(handoff_mod.sections(self.handoff, ("allowed_paths amendments",)))
        self.assertIn(result["hash"], outputs)
        self.assertIn("src/lib/**", amendments)
        self.assertNotIn(result["hash"], amendments)
        self.assertTrue(self.handoff.read_text().endswith("## Post-mortem\n- lessons\n"))

    def test_the_entry_is_stamped_as_every_record_is(self):
        result = verdict.file_verdict(self.cfg, "T-1", "tdd-reviewer", V1)
        heading = next(line for line in self.handoff.read_text().splitlines() if result["hash"] in line)
        when = heading.split(" ")[1]
        self.assertEqual(clock.parse(when).utcoffset(), datetime.timedelta(0))
        self.assertTrue(when.endswith("+00:00"), heading)

    def test_filing_is_idempotent_on_content(self):
        verdict.file_verdict(self.cfg, "T-1", "tdd-reviewer", V1)
        again = verdict.file_verdict(self.cfg, "T-1", "tdd-reviewer", dict(reversed(list(V1.items()))))
        self.assertEqual(again["handoff"], "duplicate")
        self.assertFalse(again["state"])
        self.assertEqual(self.handoff.read_text().count("agent-json:"), 1)

    def test_require_blocks_until_every_agent_filed_in_the_phase(self):
        self.assertEqual(verdict.missing(self.cfg, "T-1", ["tdd-reviewer", "architecture-reviewer"])[1],
                         ["tdd-reviewer", "architecture-reviewer"])
        verdict.file_verdict(self.cfg, "T-1", "tdd-reviewer", V1)
        verdict.file_verdict(self.cfg, "T-1", "architecture-reviewer", V2)
        self.assertEqual(verdict.missing(self.cfg, "T-1", ["tdd-reviewer", "architecture-reviewer"])[1], [])
        state.set_phase(self.cfg, "T-1", "red")
        self.assertEqual(verdict.missing(self.cfg, "T-1", ["tdd-reviewer"])[1], ["tdd-reviewer"])
        self.assertEqual(verdict.missing(self.cfg, "T-1", ["tdd-reviewer"], phase="plan")[1], [])

    def test_cli_file_and_require(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(verdict.main(self.cfg, ["require", "T-1", "tdd-reviewer"]), 1)
        self.assertIn("h verdict file T-1", err.getvalue())
        saved = sys.stdin
        sys.stdin = io.StringIO("Result:\n```json\n" + json.dumps(V1) + "\n```")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(verdict.main(self.cfg, ["file", "T-1", "tdd-reviewer"]), 0)
                self.assertEqual(verdict.main(self.cfg, ["require", "T-1", "tdd-reviewer"]), 0)
        finally:
            sys.stdin = saved

    def test_non_verdict_is_refused(self):
        with self.assertRaises(verdict.VerdictError):
            verdict.file_verdict(self.cfg, "T-1", "tdd-reviewer", {"files": []})


class Hook(Filing):
    def setUp(self):
        super().setUp()
        self._saved = (verdict.RETRY_WINDOW, verdict.RETRY_DELAY)
        verdict.RETRY_WINDOW, verdict.RETRY_DELAY = 0.05, 0.01
        self.addCleanup(lambda: (setattr(verdict, "RETRY_WINDOW", self._saved[0]), setattr(verdict, "RETRY_DELAY", self._saved[1])))

    def stop(self, agent_type="tdd-reviewer", entries=(), meta=True, transcript=True):
        path = self.root / "t" / ("agent-a1.jsonl" if transcript else "agent-missing.jsonl")
        if transcript:
            self.write("t/agent-a1.jsonl", "\n".join(json.dumps(e) for e in entries))
            if meta:
                self.write("t/agent-a1.meta.json", json.dumps({"agentType": agent_type}))
        payload = {"agent_id": "a1", "agent_transcript_path": str(path), "cwd": str(self.root)}
        return verdict.hook(self.cfg, json.dumps(payload))

    def test_review_agent_verdict_is_filed(self):
        self.assertEqual(self.stop(entries=[assistant(handback=json.dumps(V1))]), "filed")
        self.assertEqual(verdict.missing(self.cfg, "T-1", ["tdd-reviewer"])[1], [])

    def test_non_review_agent_and_missing_transcript_are_noops_without_signal(self):
        self.assertEqual(self.stop("Explore", [assistant(text=json.dumps(V1))]), "noop:not-review")
        self.assertEqual(self.stop(transcript=False), "noop:no-transcript")
        self.assertFalse([r for r in signals.load(self.cfg) if r["type"] == "hook_noop"])

    def test_review_agent_without_verdict_emits_hook_noop(self):
        self.assertEqual(self.stop(entries=[assistant(text="I could not finish")]), "noop:no-verdict")
        self.assertEqual([r for r in signals.load(self.cfg) if r["type"] == "hook_noop"][-1]["ticket"], "T-1")

    def test_no_armed_ticket_is_a_noop(self):
        state.release(self.cfg, "T-1")
        self.assertEqual(self.stop(entries=[assistant(handback=json.dumps(V1))]), "noop:no-ticket")

    def test_hook_main_never_raises_and_exits_0(self):
        with contextlib.chdir(self.root):  # garbage has no cwd: the hook falls back to the process cwd
            self.assertEqual(verdict.hook_main(io.StringIO("garbage")), 0)


class SettingsAndPreflight(GitRepoCase):
    def test_render_wires_the_subagent_stop_shim(self):
        stop = render.build(self.cfg)["hooks"]["SubagentStop"][0]["hooks"][0]["command"]
        self.assertIn("subagent_stop.py", stop)

    def test_preflight_reports_every_check(self):
        self.assertTrue(run_preflight(self.cfg)[0])
        self.write(".harness/config.toml", self.config_text.replace('checks = ["true"]', 'checks = ["true", "false", "exit 3"]'))
        self.commit_all()
        from core.records import config

        ok, lines = run_preflight(config.load(self.root))
        self.assertFalse(ok)
        self.assertEqual(sum("FAIL" in line for line in lines), 2)

    def test_preflight_warns_on_missing_optional_tools(self):
        self.write(".harness/config.toml", self.config_text
                   + '\n[worktree]\ntool = "no-such-tool-xyz"\n[review]\ncommand = "no-such-cli-xyz exec -"\n')
        self.commit_all()
        from core.records import config

        ok, lines = run_preflight(config.load(self.root))
        self.assertTrue(ok)
        text = "\n".join(lines)
        self.assertIn("falls back to `git worktree`", text)
        self.assertIn("'no-such-cli-xyz' is not installed: the reviewer sessions", text)

    def test_preflight_names_every_program_the_lens_review_runs(self):
        self.write(".harness/config.toml", self.config_text + '\n[review]\ncommand = "rev-xyz exec -"\n'
                   'node = "node-xyz"\norganiser_command = "org-xyz -"\n'
                   '[review.arbiter]\nenabled = true\ncommand = "rev-xyz --arbiter"\n')
        self.commit_all()
        from core.records import config
        from commands.review import review

        cfg = config.load(self.root)
        self.assertEqual(review.executables(cfg), [("node-xyz", "the evidence builder"),
                                                   ("rev-xyz", "the reviewer sessions, the arbiter"),
                                                   ("org-xyz", "the organiser")])
        text = "\n".join(run_preflight(cfg)[1])
        self.assertIn("'node-xyz' is not installed: the evidence builder", text)
        self.assertIn("'org-xyz' is not installed: the organiser", text)

    def test_a_single_review_needs_only_its_command(self):
        self.write(".harness/config.toml", self.config_text
                   + '\n[review]\nmode = "single"\ncommand = "rev-xyz exec -"\nnode = "node-xyz"\n')
        self.commit_all()
        from core.records import config
        from commands.review import review

        self.assertEqual(review.executables(config.load(self.root)), [("rev-xyz", "the review")])

    def test_preflight_warns_when_the_workspace_is_untrusted(self):
        from unittest import mock

        state_file = self.root.parent / f"{self.root.name}-claude-config" / ".claude.json"
        state_file.parent.mkdir()
        self.addCleanup(shutil.rmtree, state_file.parent, True)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(state_file.parent)}), \
             mock.patch.object(sessions.shutil, "which", lambda tool: f"/usr/bin/{tool}"):
            ok, lines = run_preflight(self.cfg)
            self.assertTrue(ok)  # a warning, never a failure
            self.assertIn("not a trusted Claude Code workspace", "\n".join(lines))
            state_file.write_text(json.dumps(
                {"projects": {str(self.root.resolve()): {"hasTrustDialogAccepted": True}}}))
            self.assertNotIn("trusted", "\n".join(run_preflight(self.cfg)[1]))


class CodexVersionPreflight(GitRepoCase):
    """Preflight asks an installed codex its version (WF-177, defect #184)."""

    def setUp(self):
        super().setUp()
        claude_dir = tempfile.mkdtemp(prefix="wf177-claude-")
        self.addCleanup(shutil.rmtree, claude_dir, True)
        patcher = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": claude_dir})
        patcher.start()
        self.addCleanup(patcher.stop)
        # outside self.root: a file inside it makes preflight report the worktree dirty
        self.bindir = tempfile.mkdtemp(prefix="wf177-bin-")
        self.addCleanup(shutil.rmtree, self.bindir, True)

    def _fake(self, name, script):
        """An executable shell script ``name`` in the fake bin dir; returns its path."""
        path = os.path.join(self.bindir, name)
        with open(path, "w") as handle:
            handle.write("#!/bin/sh\n" + script + "\n")
        os.chmod(path, 0o755)
        return path

    def _preflight(self, config_extra, path=None):
        """``(ok, lines)`` of preflight with ``config_extra`` appended and PATH set for the call."""
        from core.records import config

        text = self.config_text + "\n" + config_extra
        if (self.root / ".harness/config.toml").read_text() != text:  # subtests repeat a config
            self.write(".harness/config.toml", text)
            self.commit_all()
        path = path if path is not None else self.bindir + os.pathsep + os.environ.get("PATH", "")
        with mock.patch.dict(os.environ, {"PATH": path}):
            return run_preflight(config.load(self.root))

    def _fails(self, lines):
        return [line for line in lines if line.startswith("  FAIL")]

    def test_an_old_codex_fails_preflight(self):
        """@ac(WF-177:AC-01)"""
        rows = [
            ("codex-cli 0.165.0", '[review]\ncommand = "codex exec -"\n', "0.165.0", "the reviewer sessions"),
            ("codex-cli 0.99.0", '[review]\ncommand = "codex exec -"\n', "0.99.0", "the reviewer sessions"),
            ("codex-cli 0.165.0", None, "0.165.0", "the reviewer sessions"),
            ("codex-cli 0.165.0", '[review]\ncommand = "claude -p"\norganiser_command = "codex exec -"\n',
             "0.165.0", "the organiser"),
        ]
        for printed, extra, version, purpose in rows:
            with self.subTest(printed=printed, config=extra or "codex named by path"):
                codex = self._fake("codex", f'echo "{printed}"')
                self._fake("claude", 'echo "2.0.0 (Claude Code)"')
                if extra is None:
                    command = json.dumps(f"{shlex.quote(codex)} exec -")
                    extra = f"[review]\ncommand = {command}\n"
                ok, lines = self._preflight(extra)
                self.assertFalse(ok, lines)
                fails = self._fails(lines)
                self.assertEqual(len(fails), 1, lines)
                for part in ("codex", version, "0.180.0", purpose):
                    self.assertIn(part, fails[0])

    def test_a_codex_at_or_above_the_minimum_passes(self):
        """@ac(WF-177:AC-02)"""
        for version in ("0.180.0", "0.181.2"):
            with self.subTest(version=version):
                self._fake("codex", f'echo "codex-cli {version}"')
                ok, lines = self._preflight('[review]\ncommand = "codex exec -"\n')
                self.assertTrue(ok, lines)
                oks = [line for line in lines
                       if line.startswith("  ok   ") and "codex" in line and version in line]
                self.assertEqual(len(oks), 1, lines)
                self.assertEqual([line for line in self._fails(lines) if "codex" in line], [])

    def test_an_unreadable_codex_version_fails_naming_why(self):
        """@ac(WF-177:AC-03)"""
        cases = [
            ("rc", 'echo boom; exit 3', ("rc=3", "boom")),
            ("rc with a version", 'echo "codex-cli 0.181.0"; exit 2', ("rc=2", "codex-cli 0.181.0")),
            ("no version", 'echo "codex-cli dev"', ("codex-cli dev",)),
            ("timeout", 'sleep 5; echo "codex-cli 0.180.0"', ("timed out",)),
        ]
        for name, script, parts in cases:
            with self.subTest(case=name), mock.patch.object(preflight, "CODEX_VERSION_TIMEOUT", 1, create=True):
                self._fake("codex", script)
                ok, lines = self._preflight('[review]\ncommand = "codex exec -"\n')
                self.assertFalse(ok, lines)
                fails = self._fails(lines)
                self.assertEqual(len(fails), 1, lines)
                self.assertIn("could not read the codex version", fails[0])
                for part in parts:
                    self.assertIn(part, fails[0])

    def test_a_review_without_codex_is_not_version_checked(self):
        """@ac(WF-177:AC-04)"""
        marker = os.path.join(self.bindir, "claude-asked-its-version")
        self._fake("claude", f'[ "$1" = --version ] && touch {shlex.quote(marker)}; echo "nothing parseable"')
        ok, lines = self._preflight('[review]\ncommand = "claude -p"\n')
        self.assertTrue(ok, lines)
        self.assertFalse(os.path.exists(marker), "preflight ran claude --version")
        self.assertEqual([line for line in lines if "version" in line or "codex" in line], [], lines)

    def test_a_missing_codex_keeps_the_warning_only(self):
        """@ac(WF-177:AC-05)"""
        for tool in ("git", "python3"):
            os.symlink(os.path.realpath(shutil.which(tool)), os.path.join(self.bindir, tool))
        path = self.bindir + os.pathsep + "/bin"
        self.assertIsNone(shutil.which("codex", path=path))
        ok, lines = self._preflight('[review]\ncommand = "codex exec -"\n', path=path)
        self.assertIn("  warn 'codex' is not installed: the reviewer sessions will block the cross-family review",
                      lines)
        self.assertTrue(ok, lines)
        self.assertEqual([line for line in lines if "version" in line], [], lines)
