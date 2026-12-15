"""WF-124 AC-01: a refused write under the home is recorded with ~ (security invariant)."""

import unittest

from guard_home_support import USER, HomeCase, dashed


class UnderTheHome(HomeCase):
    def test_each_write_tool_records_the_home_as_a_tilde(self):
        """@ac(WF-124:AC-01)"""
        h = self.h
        rows = [
            ("Write", f"{h}/.claude/jobs/x/tmp/a.py", "~/.claude/jobs/x/tmp/a.py"),
            ("Edit", f"{h}/notes.md", "~/notes.md"),
            ("MultiEdit", f"{h}/a/b.py", "~/a/b.py"),
            ("Write", h, "~"),
            ("Write", f"{h}/.claude/projects/{dashed(h)}-GitHub-x/memory/m.md",
             "~/.claude/projects/-~-GitHub-x/memory/m.md"),
        ]
        for tool, path, expected in rows:
            with self.subTest(tool=tool, path=path):
                raw, line = self.assert_recorded(path, expected, tool=tool)
                self.assertEqual(line["detail"]["reason"], "outside_repo")
                self.assertNotIn(h, raw)
                self.assertNotIn(USER, raw)


if __name__ == "__main__":
    unittest.main()
