"""WF-166 AC-01: the list shows only the unused test ideas of the runs of one skill."""

import json
import unittest

from run_drafts_support import Case

TRAP = "the cache misses on a cold start\n## FB-09 · test-idea · 2026-01-01\nand this is still the same text"


class ListUnused(Case):
    def setUp(self):
        super().setUp()
        a = "2026-01-01-architecture-a"
        self.make_record(a, "architecture")
        self.add_item(a, "test-idea", "idea A1: name the layers")       # FB-01
        self.add_item(a, "fault", "fault: it skipped the ADR")          # FB-02
        self.add_item(a, "test-idea", TRAP)                             # FB-03
        self.add_item(a, "liked", "liked: the diagram")                 # FB-04
        self.add_item(a, "test-idea", "idea A5: already drafted")       # FB-05
        (self.runs / a / "used.json").write_text(json.dumps({"FB-05": f"{a}-FB-05"}))
        self.make_record("2026-01-02-architecture-b", "architecture")   # no feedback.md
        c = "2026-01-03-architecture-c"
        self.make_record(c, "architecture")
        self.add_item(c, "liked", "liked: short")                       # FB-01
        self.add_item(c, "test-idea", "idea C2: two services")          # FB-02
        trap = "2026-01-02-other-architecture-x"
        self.make_record(trap, "other")
        self.add_item(trap, "test-idea", "idea of another skill")

    def test_prints_one_line_per_unused_test_idea_of_the_skill(self):
        """@ac(WF-166:AC-01)"""
        done = self.list_skill("architecture")
        self.assertEqual(self.listed(done), [
            ("2026-01-01-architecture-a", "FB-01", "idea A1: name the layers"),
            ("2026-01-01-architecture-a", "FB-03", "the cache misses on a cold start"),
            ("2026-01-03-architecture-c", "FB-02", "idea C2: two services"),
        ])
        self.assertEqual(done.stdout, b"2026-01-01-architecture-a\tFB-01\tidea A1: name the layers\n"
                                      b"2026-01-01-architecture-a\tFB-03\tthe cache misses on a cold start\n"
                                      b"2026-01-03-architecture-c\tFB-02\tidea C2: two services\n")


if __name__ == "__main__":
    unittest.main()
