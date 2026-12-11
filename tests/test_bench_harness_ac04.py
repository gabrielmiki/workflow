"""WF-98 AC-04: the ticket is written from the instruction.  @ac(WF-98:AC-04)"""

import re
import tomllib
import unittest

from bench_harness_support import (INSTRUCTION, STEPS, RecordingEnv, h, run_steps, scratch_install,
                                   trial_mod)

TICKET = "work/tickets/BENCH-1.md"
NASTY = ("<!-- a comment -->\nAdd `--top N` to it.\nIt's $(not) run; neither is `$HOME` or \\n.\n"
         "### a sub-heading is fine\n")


def description(text):
    """The text between `## Description` and the next `## ` heading, one blank line each side removed."""
    m = re.search(r"^## Description\n(.*?)(?=^## )", text, re.S | re.M)
    body = m.group(1) if m else ""
    if body.startswith("\n"):
        body = body[1:]
    if body.endswith("\n\n"):
        body = body[:-1]
    return body.rstrip("\n")


class TicketFromInstruction(unittest.TestCase):
    def test_the_ticket_validates_and_holds_the_instruction_verbatim(self):
        """@ac(WF-98:AC-04)"""
        mod = trial_mod(self)
        repo = scratch_install(self, "HEAD")
        text = mod.ticket_text(INSTRUCTION)
        (repo / TICKET).write_text(text)
        p = h(repo, "ticket", "validate", TICKET)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(description(text), INSTRUCTION.rstrip("\n"))

    def test_the_ticket_reaches_the_container_byte_for_byte(self):
        """@ac(WF-98:AC-04)"""
        mod = trial_mod(self)
        env = RecordingEnv()
        _, err = run_steps(self, env, instruction=NASTY)
        self.assertIsNone(err)
        sent = [c[2] for c in env.uploads() if c[0] == "upload_file" and c[1] == f"/app/{TICKET}"]
        self.assertEqual(sent, [mod.ticket_text(NASTY).encode()])
        self.assertEqual(description(mod.ticket_text(NASTY)), NASTY.rstrip("\n"))
        self.assertTrue([c for c in env.execs() if STEPS["ticket"] in c[1]], "the ticket is never committed")

    def test_a_title_outside_the_basic_plane_is_valid_toml(self):
        """@ac(WF-98:AC-04) Review F-02: JSON escapes an emoji as surrogates, which TOML refuses."""
        mod = trial_mod(self)
        text = mod.ticket_text("Add \U0001F680 output.\n")
        front = tomllib.loads(text.split("+++")[1])
        self.assertEqual(front["title"], "Add \U0001F680 output")

    def test_a_leading_blank_line_of_the_instruction_survives(self):
        """@ac(WF-98:AC-04) Review F-04: the Description keeps the instruction verbatim."""
        mod = trial_mod(self)
        for instruction in ("\nAdd a feature.\n", "\n\nAdd a feature.\n", "Add a feature.\n"):
            with self.subTest(instruction=instruction):
                self.assertEqual(description(mod.ticket_text(instruction)), instruction.rstrip("\n"))

    def test_an_instruction_that_opens_a_section_is_refused_before_anything_runs(self):
        """@ac(WF-98:AC-04)"""
        mod = trial_mod(self)
        bad = "Do the thing.\n## Scope\nsneaky\n"
        with self.assertRaises(Exception) as cm:
            mod.ticket_text(bad)
        self.assertIn("## Scope", str(cm.exception))
        env = RecordingEnv()
        _, err = run_steps(self, env, instruction=bad)
        self.assertIsNotNone(err)
        self.assertIn("## Scope", str(err))
        self.assertEqual(env.calls, [])


if __name__ == "__main__":
    unittest.main()
