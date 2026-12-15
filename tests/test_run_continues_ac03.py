"""WF-132 AC-03: /ac-red goes on to /ac-green under /ticket-run, in both RED orders."""

import unittest

from run_continues_support import CommandCase

ORDERS = (("all", '"all"', "`/ac-green <ID> AC-01`"),
          ("per-ac", '"per-ac"', "`/ac-green <ID> <AC>`"))


class AcRed(CommandCase):
    def test_red_does_not_end_a_ticket_run(self):
        """@ac(WF-132:AC-03)"""
        para = self.paragraph_after_stop("ac-red.md")
        for order, word, target in ORDERS:
            with self.subTest(order=order):
                self.assert_holds(para, word, target)


if __name__ == "__main__":
    unittest.main()
