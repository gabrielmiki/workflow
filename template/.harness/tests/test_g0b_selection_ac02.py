"""WF-182 AC-02: the in-tree layout keeps selecting only the touched module's tests."""

import unittest

from g0b_selection_support import CORE, G0bCase, g0b_config

AREAS = CORE + 'test_dirs = ["src/*/tests"]\n'


class InTreeLayout(G0bCase):
    config_text = g0b_config(AREAS, area_always=["src/shared/tests"])
    dirs = ("src/app/tests", "src/billing/tests", "src/shared/tests")

    def test_only_the_touched_module_and_area_always_are_selected(self):
        # @ac(WF-182:AC-02)
        self.change("src/billing/x.py")
        code, out, err = self.run_g0b()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.received(),
                         [str(self.root / "src/billing/tests"), str(self.root / "src/shared/tests")])


if __name__ == "__main__":
    unittest.main()
