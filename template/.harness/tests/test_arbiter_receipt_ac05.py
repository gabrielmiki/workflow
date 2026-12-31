"""WF-178 AC-05: the question lives in the packet the prompt names, and its nonce is the last line."""

import re
import unittest
from pathlib import Path

import test_lenses

QUESTION = "Take {lens} A or B?"


class Packet(test_lenses.ArbiterHelpers, test_lenses.LensCase):
    # @ac(WF-178:AC-05)
    def test_the_prompt_names_one_packet_that_ends_with_the_nonce(self):
        self.enable()
        code, out = self.ask(question=QUESTION)
        self.assertEqual(code, 0, out)
        prompt = Path(str(self.lctrl) + ".arbiter").read_text()
        named = re.findall(r"^Your question packet: `([^`]+)`$", prompt, re.M)
        self.assertEqual(len(named), 1, prompt)
        packets = self.packets()
        self.assertEqual([p["path"] for p in packets], named)  # the session opened that file
        text = packets[0]["text"]
        self.assertIn(QUESTION, text)
        self.assertRegex(text.splitlines()[-1], r"^packet-nonce: [0-9a-f]{32}$")
        self.assertTrue(text.endswith("\n"))
        self.assertNotIn(QUESTION, prompt)
        self.assertFalse(re.findall(r"\{[a-z_]+\}", prompt))
        self.assertIn("to the end", prompt)
        self.assertIn("packet_nonce", prompt)


if __name__ == "__main__":
    unittest.main()
