"""WF-101 AC-07: a failed post keeps the report.  @ac(WF-101:AC-07)"""

import unittest

from bench_ab_support import ab_mod, run, the_run, world, argv


class FailedPost(unittest.TestCase):
    def check(self, w, args, *texts):
        code, _, err = run(self, w, args)
        self.assertEqual(code, 0, err)
        self.assertTrue((the_run(self, w) / "report.md").is_file())
        for text in texts:
            self.assertIn(text, err)

    def test_gh_exiting_1(self):
        """@ac(WF-101:AC-07)"""
        ab_mod(self)
        w = world(self, tasks=("t1",), gh_exit=1)
        self.check(w, argv(w, "base", "head", "quick", "--pr", "7"), "gh", "exit 1")

    def test_gh_missing(self):
        """@ac(WF-101:AC-07)"""
        ab_mod(self)
        w = world(self, tasks=("t1",))
        args = argv(w, "base", "head", "quick", "--pr", "7")
        args[args.index("--gh") + 1] = str(w.tmp / "missing-prog")
        self.check(w, args, "gh")


if __name__ == "__main__":
    unittest.main()
