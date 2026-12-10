import contextlib
import datetime
import io
import json
import os
import shutil
import sys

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
