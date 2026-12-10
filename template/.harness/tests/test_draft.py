"""A draft state files the pre-approval review without arming the guard; prompt rules."""

import json
import unittest
from pathlib import Path

from support import RepoCase

from core.rules import scope
from core.records import signals
from core.records import state
from commands.run import statecmd
from commands.review import status as status_mod
from commands.review import verdict

TEMPLATE = Path(__file__).resolve().parents[2]
HANDOFF = "work/handoffs/core/T-1-x.md"


class Draft(RepoCase):
    def setUp(self):
        super().setUp()
        self.write(HANDOFF, "# T-1: x DRAFT — not yet approved\n\n## Post-mortem\n")
        state.draft(self.cfg, "T-1", "core", HANDOFF)

    def test_a_draft_is_not_armed_but_files_verdicts(self):
        st = state.read(self.cfg, "T-1")
        self.assertEqual((st["status"], st["phase"], st["allowed_paths"]), ("draft", "normalize", []))
        self.assertNotIn("draft", scope.ARMED_STATUSES)
        self.assertEqual(state.active_ticket(self.cfg), "T-1")
        verdict.file_verdict(self.cfg, "T-1", "tdd-reviewer", {"verdict": "READY", "findings": []})
        self.assertEqual(verdict.missing(self.cfg, "T-1", ["tdd-reviewer"])[1], [])

    def test_init_keeps_the_drafts_verdicts_and_start(self):
        started = state.read(self.cfg, "T-1")["started_at"]
        verdict.file_verdict(self.cfg, "T-1", "tdd-reviewer", {"verdict": "READY", "findings": []})
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"], handoff=HANDOFF)
        st = state.read(self.cfg, "T-1")
        self.assertEqual(st["status"], "in_progress")
        self.assertEqual(st["started_at"], started)
        self.assertEqual(verdict.missing(self.cfg, "T-1", ["tdd-reviewer"], phase="normalize")[1], [])
        self.assertEqual(len([r for r in signals.load(self.cfg) if r["type"] == "phase"]), 1)

    def test_a_re_init_of_an_armed_ticket_drops_old_verdicts(self):
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"], handoff=HANDOFF)
        verdict.file_verdict(self.cfg, "T-1", "tdd-reviewer", {"verdict": "READY", "findings": []})
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01", "AC-02"], handoff=HANDOFF)
        self.assertEqual(state.read(self.cfg, "T-1")["verdicts"], [])

    def test_draft_refuses_an_armed_ticket_and_needs_a_handoff(self):
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"], handoff=HANDOFF)
        with self.assertRaises(state.StateError):
            state.draft(self.cfg, "T-1", "core", HANDOFF)
        with self.assertRaises(state.StateError):
            state.draft(self.cfg, "T-2", "core", HANDOFF)  # T-1 is armed
        with self.assertRaises(state.StateError):
            state.draft(self.cfg, "T-3", "core", "")

    def test_a_draft_only_aborts_and_an_aborted_draft_does_not_resume(self):
        with self.assertRaises(state.StateError):
            status_mod.set_status(self.cfg, "T-1", "in_progress")
        status_mod.set_status(self.cfg, "T-1", "aborted", reason="normalize: the human stopped it")
        with self.assertRaises(state.StateError) as caught:
            status_mod.set_status(self.cfg, "T-1", "in_progress")
        self.assertIn("re-run /ticket-normalize", str(caught.exception))

    def test_cli(self):
        state.release(self.cfg, "T-1")
        self.assertEqual(statecmd.main(self.cfg, ["draft", "T-1", "--area", "core", "--handoff", HANDOFF]), 0)
        self.assertEqual(statecmd.main(self.cfg, ["draft", "T-1", "--area", "core"]), 2)


class PromptRules(unittest.TestCase):
    def read(self, rel):
        return (TEMPLATE / rel).read_text(encoding="utf-8")

    def test_normalize_reviews_the_draft_before_the_one_question(self):
        text = self.read(".claude/commands/ticket-normalize.md")
        self.assertLess(text.index("h state draft"), text.index("Then ask the human once"))
        self.assertLess(text.index("Run **Step 2**"), text.index("Then ask the human once"))
        self.assertLess(text.index("Then ask the human once"), text.index("h state init"))

    def test_red_and_final_rules(self):
        self.assertIn("negative claim names its outside observation", self.read(".claude/commands/ac-red.md"))
        reviewer = self.read(".claude/agents/tdd-reviewer.md")
        self.assertIn("RED negative claim without an outside observation", reviewer)
        self.assertIn("deletion-insensitive", reviewer)

    def test_g2_does_not_hand_emit_gate_failures(self):
        self.assertNotIn("--type gate_failure", self.read(".claude/commands/ticket-run.md"))
