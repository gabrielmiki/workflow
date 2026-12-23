"""WF-169 AC-03: ``--top`` beyond the suite lists everything; a ``--top`` that is not a positive integer runs nothing."""

import unittest

from slow_tests_support import Case

MARKING = {name: f'Path(__file__).with_name("ran_{name}").write_text("x")' for name in ("test_a", "test_b", "test_c")}


class TopBounds(Case):

    def test_top_beyond_suite_lists_all(self):
        """@ac(WF-169:AC-03)"""
        folder = self.folder(**MARKING)
        done = self.run_script("--top", "5", "--start-dir", str(folder))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(self.timing_lines(done.stdout)), 3, done.stdout)
        self.assertEqual(len(list(folder.glob("ran_*"))), 3)

    def test_bad_top_refused_before_any_test_runs(self):
        """@ac(WF-169:AC-03)"""
        for top in ("0", "-1", "x"):
            with self.subTest(top=top):
                folder = self.folder(**MARKING)
                done = self.run_script("--top", top, "--start-dir", str(folder))
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertEqual(done.stdout, "")
                self.assertIn("--top", done.stderr)
                self.assertEqual(list(folder.glob("ran_*")), [])


if __name__ == "__main__":
    unittest.main()
