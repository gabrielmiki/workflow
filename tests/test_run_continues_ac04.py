"""WF-132 AC-04: /ticket-run says the closing stops of the step commands do not end the run."""

import re
import unittest

from run_continues_support import flat, paragraphs, section

ACGREEN = "Under this driver `/ac-green` continues to the next AC instead of stopping."


def sentences(text):
    return re.split(r"(?<=[.!?])\s+", flat(text))


class TicketRun(unittest.TestCase):
    def test_section_1_names_the_closing_stops(self):
        """@ac(WF-132:AC-04)"""
        text = section("ticket-run.md", "## 1. Load and normalize")
        hits = [s for s in sentences(text)
                if "`/ticket-load`" in s and "`/ticket-normalize`" in s and "closing stop" in s]
        self.assertTrue(hits, "no sentence in §1 names both commands and their closing stop")

    def test_section_2_names_ac_reds_closing_stop(self):
        """@ac(WF-132:AC-04)"""
        text = section("ticket-run.md", "## 2. RED and GREEN (`tdd` areas)")
        paras = [p for p in paragraphs(text) if ACGREEN in p]
        self.assertEqual(len(paras), 1, "the /ac-green line is gone or repeated")
        before = paras[0][:paras[0].index(ACGREEN)]
        self.assertIn("`/ac-red`", before)
        self.assertIn("closing stop", before)


if __name__ == "__main__":
    unittest.main()
