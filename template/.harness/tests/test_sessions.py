import datetime
import json
import os
import shlex
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.ports import sessions


class ClaudeCodeCommands(unittest.TestCase):
    def setUp(self):
        self.agent = sessions.agent()
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_headless_is_claude_p_with_the_caps_and_the_project_settings(self):
        self.assertEqual(
            self.agent.headless("/ticket-run T-1", permission_mode="acceptEdits", max_turns=9, settings_path="/s.json"),
            ["claude", "-p", "/ticket-run T-1", "--permission-mode", "acceptEdits", "--max-turns", "9",
             "--settings", "/s.json"])

    def test_run_headless_runs_the_session_with_stdin_closed_and_returns_its_rc(self):
        script = self.root / "agent.py"
        script.write_text("import json, os, sys\n"
                          "json.dump({'argv': sys.argv[1:], 'stdin': sys.stdin.read(), 'cwd': os.getcwd()},"
                          " open('seen.json', 'w'))\nsys.exit(7)\n")
        agent = sessions.agent(shlex.join([sys.executable, str(script)]))
        res = agent.run_headless("/ticket-run T-1", cwd=self.root, timeout=60, permission_mode="m",
                                 max_turns=2, settings_path="s.json")
        self.assertEqual((res.rc, res.timed_out, res.missing), (7, False, False))
        seen = json.loads((self.root / "seen.json").read_text())
        self.assertEqual(seen["argv"][:2], ["-p", "/ticket-run T-1"])
        self.assertEqual((seen["stdin"], Path(seen["cwd"]).resolve()), ("", self.root.resolve()))

    def test_a_command_with_its_own_arguments_keeps_them(self):
        agent = sessions.agent("env X=1 claude")
        self.assertEqual(agent.executable, "env")
        self.assertEqual(agent.headless("p", permission_mode="m", max_turns=1, settings_path="s")[:4],
                         ["env", "X=1", "claude", "-p"])

    def test_interactive_spawns_or_resumes_with_the_same_rules(self):
        slot = self.root / ".harness" / "run" / "fleet" / "slots" / "T-1"
        common = dict(root=self.root, cwd=slot, model="m1", effort="", permission_mode="auto",
                      system_prompt="RULES")
        fresh = shlex.split(self.agent.interactive(**common, prompt="/ticket-run T-1", resume=False))
        resumed = shlex.split(self.agent.interactive(**common, prompt="again", resume=True))
        self.assertEqual(fresh[:5], ["claude", "--model", "m1", "--permission-mode", "auto"])
        self.assertNotIn("--effort", fresh)
        self.assertEqual(fresh[-3:], ["--append-system-prompt", "RULES", "/ticket-run T-1"])
        self.assertEqual(resumed[-4:], ["--append-system-prompt", "RULES", "--continue", "again"])
        settings = json.loads(fresh[fresh.index("--settings") + 1])
        self.assertFalse(settings["promptSuggestionEnabled"])
        self.assertIn(str(self.root.resolve() / "CLAUDE.md"), settings["claudeMdExcludes"])

    def test_the_trust_dialog_and_the_trust_record(self):
        self.assertTrue(self.agent.on_trust_dialog("…\n❯ 1. Yes, I trust this folder\n"))
        self.assertFalse(self.agent.on_trust_dialog("> /ticket-run T-1"))
        config_dir = self.root / "claude-config"
        record = config_dir / ".claude.json"
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(config_dir)}), \
             mock.patch.object(sessions.shutil, "which", lambda tool: f"/usr/bin/{tool}"):
            self.assertIsNone(self.agent.trusted(self.root))  # no record: cannot tell
            self.assertIsNotNone(self.agent.headless_trust_warning(self.root))
            config_dir.mkdir()
            record.write_text(json.dumps({"projects": {str(self.root.resolve()): {"hasTrustDialogAccepted": True}}}))
            # The record under $CLAUDE_CONFIG_DIR is the one read, by fleet and preflight alike.
            self.assertTrue(self.agent.trusted(self.root))
            self.assertIsNone(self.agent.headless_trust_warning(self.root))
            # A trusted folder covers the folders inside it, for both.
            self.assertTrue(self.agent.trusted(self.root / "a" / "b"))
            self.assertIsNone(self.agent.headless_trust_warning(self.root / "a" / "b"))
            self.assertFalse(self.agent.trusted(self.root.parent))
            self.assertIsNotNone(self.agent.headless_trust_warning(self.root.parent))


if __name__ == "__main__":
    unittest.main()


class WorkersStart(unittest.TestCase):
    """``Workers.start``: the one call fleet makes to open a worker; tmux stays behind it."""

    def setUp(self):
        self.workers = sessions.Workers(sessions.agent(), "toy-fleet")
        self.kw = dict(root=Path("/repo"), cwd="/repo/slot", env={"HARNESS_FLEET_TICKET": "T-1"}, model="m",
                       effort="e", permission_mode="acceptEdits", system_prompt="rules", prompt="/ticket-run T-1")

    def test_it_returns_the_window_id_and_adds_the_agent_env(self):
        with mock.patch.object(sessions, "_open_window", return_value=(0, "noise\n@7\n")) as opened:
            self.assertEqual(self.workers.start("T-1", **self.kw), "@7")
        session, name, cwd, env, command = opened.call_args.args
        self.assertEqual((session, name, cwd), ("toy-fleet", "T-1", "/repo/slot"))
        self.assertEqual(env, {"HARNESS_FLEET_TICKET": "T-1", **sessions.agent().env})
        self.assertIn("/ticket-run T-1", command)

    def test_a_failed_open_raises_start_error_with_the_output(self):
        with mock.patch.object(sessions, "_open_window", return_value=(1, "no server running")):
            with self.assertRaises(sessions.StartError) as caught:
                self.workers.start("T-1", **self.kw)
        self.assertEqual(str(caught.exception), "tmux could not open a window: no server running")

    def test_attach_names_the_session(self):
        self.assertEqual(self.workers.attach, "tmux attach -t toy-fleet")


class WorkersAnswers(unittest.TestCase):
    """What fleet asks ``Workers`` instead of the agent: last write, trust, name."""

    def test_last_wrote_trusted_and_label_without_the_agent(self):
        projects = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, projects, True)
        workers = sessions.Workers(sessions.agent(), "toy-fleet")
        self.assertFalse(hasattr(workers, "agent"))
        self.assertEqual(workers.label, "Claude Code")
        with mock.patch.object(sessions, "PROJECTS_DIR", projects):
            self.assertIsNone(workers.last_wrote("/repo/slot"))
            folder = projects / "-repo-slot"
            folder.mkdir()
            for name, at in (("a.jsonl", 1_000_000), ("b.jsonl", 2_000_000)):
                (folder / name).write_text("{}\n")
                os.utime(folder / name, (at, at))
            self.assertEqual(workers.last_wrote("/repo/slot"),
                             datetime.datetime.fromtimestamp(2_000_000, datetime.UTC))
        with mock.patch.object(sessions.ClaudeCode, "trusted", return_value=False) as trusted:
            self.assertIs(workers.trusted("/repo/slot"), False)
        trusted.assert_called_once_with(Path("/repo/slot"))

