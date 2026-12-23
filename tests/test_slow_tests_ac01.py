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

    def test_import_time_output_stays_off_stdout(self):
        """@ac(WF-169:AC-01) A module that prints while discovery imports it adds nothing to stdout (WF-169 FU-3)."""
        folder = self.folder(test_a="pass")
        (folder / "test_noisy.py").write_text(
            'print("noise at import")\nimport unittest\n\n\nclass Noisy(unittest.TestCase):\n'
            '    def test_n(self):\n        pass\n')
        done = self.run_script("--start-dir", str(folder))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("noise", done.stdout)
        self.assertIn("noise at import", done.stderr)
        self.assertEqual(sorted(tid for _, tid in self.timing_lines(done.stdout)),
                         [test_id("test_a"), "test_noisy.Noisy.test_n"])


if __name__ == "__main__":
    unittest.main()
