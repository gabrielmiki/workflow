"""WF-182 AC-01: a top-level tests folder of the touched area is selected by G0b."""

import unittest

from g0b_selection_support import G0bCase, g0b_config

AREAS = '''[areas.storage]
paths = ["src/pkg/storage/**"]
loop  = "tdd"
test_dirs = ["tests/storage"]

[areas.api]
paths = ["src/pkg/api/**"]
loop  = "tdd"
test_dirs = ["tests/api"]
'''


class TopLevelTestsFolder(G0bCase):
    config_text = g0b_config(AREAS)
    dirs = ("src/pkg/storage", "src/pkg/api", "tests/storage", "tests/api")
    area = "storage"
    allowed = ("src/pkg/storage/**",)

    def test_touched_area_selects_its_own_top_level_folder(self):
        # @ac(WF-182:AC-01)
        self.change("src/pkg/storage/x.py")
        code, out, err = self.run_g0b()
        self.assertEqual(code, 0, out + err)
        self.assertTrue(self.area_log().exists(), "the area command never ran:\n" + out)
        self.assertEqual(self.received(), [str(self.root / "tests/storage")])
        record = self.record()
        self.assertTrue(record["ok"])
        self.assertEqual(record.get("selected"), 1)
        self.assertEqual(record.get("dirs"), ["tests/storage"])


if __name__ == "__main__":
    unittest.main()
