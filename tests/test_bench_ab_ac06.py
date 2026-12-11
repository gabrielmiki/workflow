"""WF-101 AC-06: the report is posted when asked.  @ac(WF-101:AC-06)"""

import unittest

from bench_ab_support import ab_mod, run, the_run, tool_records, world, argv


class Posted(unittest.TestCase):
    def test_with_a_pr_number_the_report_is_posted_once(self):
        """@ac(WF-101:AC-06)"""
        ab_mod(self)
        w = world(self, tasks=("t1",))
        code, _, err = run(self, w, argv(w, "base", "head", "quick", "--pr", "7"))
        self.assertEqual(code, 0, err)
        report = the_run(self, w) / "report.md"
        gh = tool_records(w, "gh")
        self.assertEqual([r["argv"] for r in gh], [["pr", "comment", "7", "--body-file", str(report)]])
        self.assertEqual(w.gh_body.read_text(), report.read_text())

    def test_without_a_pr_number_gh_is_never_called(self):
        """@ac(WF-101:AC-06)"""
        ab_mod(self)
        w = world(self, tasks=("t1",))
        code, _, err = run(self, w, argv(w))
        self.assertEqual(code, 0, err)
        self.assertEqual(tool_records(w, "gh"), [])
        self.assertTrue((the_run(self, w) / "report.md").is_file())


if __name__ == "__main__":
    unittest.main()
