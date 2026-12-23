"""WF-169 AC-02: a failing suite exits 1, every test still gets its timing line, and stderr names the failures."""

import unittest

from slow_tests_support import Case, test_id


class FailingSuite(Case):

    def test_failure_and_error_reported(self):
        """@ac(WF-169:AC-02)"""
        folder = self.folder(test_pass="pass",
                             test_fail="self.assertEqual(1, 2)",
                             test_error='raise RuntimeError("boom")')
        done = self.run_script("--start-dir", str(folder))
        self.assertEqual(done.returncode, 1, done.stderr)
        ids = [tid for _, tid in self.timing_lines(done.stdout)]
        self.assertEqual(sorted(ids), sorted(test_id(n) for n in ("test_pass", "test_fail", "test_error")))
        self.assertIn(test_id("test_fail"), done.stderr)
        self.assertIn(test_id("test_error"), done.stderr)
        self.assertNotIn(test_id("test_pass"), done.stderr)


if __name__ == "__main__":
    unittest.main()
