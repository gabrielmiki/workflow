"""WF-169 AC-01: the slowest tests are listed in order, and stdout holds only the timing lines."""

import unittest

from slow_tests_support import Case, test_id


class SlowestFirst(Case):

    def test_top_two_slowest_in_order(self):
        """@ac(WF-169:AC-01)"""
        folder = self.folder(test_a='time.sleep(0.30)\nprint("noise from a")',
                             test_b='time.sleep(0.05)\nprint("noise from b")',
                             test_c='time.sleep(0.60)\nprint("noise from c")')
        done = self.run_script("--top", "2", "--start-dir", str(folder))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("noise", done.stdout)
        lines = self.timing_lines(done.stdout)
        self.assertEqual([tid for _, tid in lines], [test_id("test_c"), test_id("test_a")], done.stdout)
        self.assertGreaterEqual(lines[0][0], 0.60)
        self.assertGreaterEqual(lines[1][0], 0.30)


if __name__ == "__main__":
    unittest.main()
