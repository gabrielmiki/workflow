import json
import shlex
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sessions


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
        record = self.root / "claude.json"
        with mock.patch.object(sessions, "CLAUDE_CONFIG", record):
            self.assertIsNone(self.agent.trusted(self.root))  # no record: cannot tell
            record.write_text(json.dumps({"projects": {str(self.root.resolve()): {"hasTrustDialogAccepted": True}}}))
            self.assertTrue(self.agent.trusted(self.root / "a" / "b"))  # a folder above counts
            self.assertFalse(self.agent.trusted(self.root.parent))


if __name__ == "__main__":
    unittest.main()
