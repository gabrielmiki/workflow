"""WF-167 AC-06: two log sections with the same skill and date get distinct folders."""

import unittest

from run_backfill_support import Case

LOG = "## alpha, morning (2026-03-01)\n\nEarly.\n\n## alpha, afternoon (2026-03-01)\n\nLate.\n"


class SameDay(Case):
    def test_the_second_section_gets_a_suffixed_folder(self):
        """@ac(WF-167:AC-06)"""
        printed = self.run_ok("log", self.log_file(LOG), "--project", "pilot")
        first, second = self.runs / "2026-03-01-alpha-pilot", self.runs / "2026-03-01-alpha-pilot-2"
        self.assertEqual(printed, [first, second])
        self.assertEqual(self.records(), [first.name, second.name])
        self.assertEqual(self.meta(first)["what"], "morning")
        self.assertEqual(self.meta(second)["what"], "afternoon")
        self.assertEqual(self.feedback(first), [("FB-01", "note", [], b"Early.")])
        self.assertEqual(self.feedback(second), [("FB-01", "note", [], b"Late.")])


if __name__ == "__main__":
    unittest.main()
