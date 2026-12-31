"""WF-178 AC-03: an arbiter answer that echoes its receipt is advice, as before."""

import unittest

import test_lenses


class EchoedReceipt(test_lenses.ArbiterHelpers, test_lenses.LensCase):
    # @ac(WF-178:AC-03)
    def test_an_echoed_receipt_is_recorded_as_advice_without_it(self):
        self.enable()
        self.lens_control(arbiter_receipt="echo")
        code, out = self.ask()
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.packets()), 1)  # the advice rests on a packet the session read
        detail = self.pause()["detail"]
        self.assertNotIn("arbiter_status", detail)  # an answered record carries the answer, not a status
        self.assertEqual(detail["arbiter"]["option"], "A")
        self.assertNotIn("schema_version", detail["arbiter"])
        self.assertNotIn("packet_nonce", detail["arbiter"])
        self.assertIn("advice only", out)
        self.assertIn("The human still decides", out)


if __name__ == "__main__":
    unittest.main()
