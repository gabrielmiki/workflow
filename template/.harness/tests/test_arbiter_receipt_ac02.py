"""WF-178 AC-02: an arbiter answer with a wrong receipt is unavailable."""

import unittest

import test_lenses


class WrongReceipt(test_lenses.ArbiterHelpers, test_lenses.LensCase):
    # @ac(WF-178:AC-02)
    def test_a_session_that_echoes_another_value_is_unavailable(self):
        self.enable()
        self.lens_control(arbiter_receipt="wrong")
        code, out = self.ask()
        self.assertEqual(len(self.packets()), 1)  # it did open its packet, then answered with another value
        self.assert_unavailable(code, out)


if __name__ == "__main__":
    unittest.main()
