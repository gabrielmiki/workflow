"""WF-182 AC-03: an empty G0b selection is visible in the output and in the gate record."""

import unittest

from g0b_selection_support import CORE, G0bCase, g0b_config

AREAS = CORE + 'test_dirs = ["src/*/tests"]\n'


class EmptySelection(G0bCase):
    config_text = g0b_config(AREAS)
    dirs = ("src/app/tests",)

    def test_nothing_selected_is_said_and_recorded(self):
        # @ac(WF-182:AC-03)
        self.change("src/lonely/x.py")
        code, out, err = self.run_g0b()
        self.assertEqual(code, 0, out + err)
        self.assertFalse(self.area_log().exists(), "the area command ran with nothing selected")
        self.assertIn("==> G0b: selected 0 test directories, nothing to run", out.splitlines())
        record = self.record()
        self.assertIs(record["ok"], True)
        self.assertEqual(record.get("selected"), 0)
        self.assertEqual(record.get("dirs"), [])


if __name__ == "__main__":
    unittest.main()
