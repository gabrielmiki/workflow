"""WF-132 AC-02: /ticket-normalize goes on to RED under /ticket-run."""

import unittest

from run_continues_support import CommandCase, read


class TicketNormalize(CommandCase):
    def test_step_5_does_not_end_a_ticket_run(self):
        """@ac(WF-132:AC-02)"""
        para = self.paragraph_after_stop("ticket-normalize.md")
        self.assert_holds(para, "`/ac-red <ID>`", "`verify-only`", "G0", "Step 1c")

    def test_the_approval_still_comes_before_the_guard_is_armed(self):
        """@ac(WF-132:AC-02): the order test_draft.py pins is unchanged."""
        text = read("ticket-normalize.md")
        self.assertLess(text.index("h state draft"), text.index("Then ask the human once"))
        self.assertLess(text.index("Run **Step 2**"), text.index("Then ask the human once"))
        self.assertLess(text.index("Then ask the human once"), text.index("h state init"))


if __name__ == "__main__":
    unittest.main()
