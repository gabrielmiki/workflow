"""WF-132 AC-01: /ticket-load goes on to /ticket-normalize under /ticket-run."""

import unittest

from run_continues_support import CommandCase


class TicketLoad(CommandCase):
    def test_the_summary_does_not_end_a_ticket_run(self):
        """@ac(WF-132:AC-01)"""
        para = self.paragraph_after_stop("ticket-load.md")
        self.assert_holds(para, "`/ticket-normalize <ID>`", "ask-once gate", "still waiting")


if __name__ == "__main__":
    unittest.main()
