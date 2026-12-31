"""WF-178 AC-01: an arbiter session that read nothing never yields advice (the pilot's case)."""

import unittest

import test_lenses


class NoReceipt(test_lenses.ArbiterHelpers, test_lenses.LensCase):
    # @ac(WF-178:AC-01)
    def test_a_session_that_opened_no_file_is_unavailable(self):
        self.enable()
        self.lens_control(arbiter_receipt="none")
        code, out = self.ask()
        self.assertIn("arbiter", self.calls())
        self.assertEqual(self.packets(), [])  # the session itself reports it opened nothing
        self.assert_unavailable(code, out)


if __name__ == "__main__":
    unittest.main()
