"""WF-178 AC-04: each arbiter consultation gets a fresh nonce; a replayed one is refused."""

import unittest

import test_lenses


class FreshNonce(test_lenses.ArbiterHelpers, test_lenses.LensCase):
    # @ac(WF-178:AC-04)
    def test_two_packets_differ_and_a_replay_is_unavailable(self):
        self.enable()
        self.lens_control(arbiter_receipt="echo")
        for _ in range(2):
            self.assertEqual(self.ask()[0], 0)
        packets = self.packets()
        self.assertEqual(len(packets), 2)
        first, second = (p["text"].strip().splitlines()[-1] for p in packets)
        self.assertRegex(first, r"^packet-nonce: [0-9a-f]{32}$")
        self.assertNotEqual(first, second)
        self.lens_control(arbiter_receipt="replay")
        self.assert_unavailable(*self.ask())


if __name__ == "__main__":
    unittest.main()
