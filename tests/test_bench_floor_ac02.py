"""WF-103 AC-02: a cached floor whose key matches is reused."""

import subprocess
import unittest

from bench_ab_support import GIT, TIP, rev
from bench_floor_support import QUICK, again, commit, costs, entry, first, floor_line, last_report


class Reused(unittest.TestCase):
    def setUp(self):
        self.w, code, _, err, jobs = first(self, costs(0.50, 0.90, 0.30, 0.50), tasks=("t1", "t2", "t3"))
        self.assertEqual((code, len(jobs)), (0, 8), err)
        self.path, self.entry = entry(self, self.w)
        self.bytes = self.path.read_bytes()

    def check(self, *extra, name="base", **kw):
        code, out, err, jobs = again(self, self.w, [], *extra, **kw)
        self.assertEqual((code, jobs), (0, QUICK), err)
        self.assertNotIn("floor", out.replace(str(self.w.tmp), ""))
        self.assertEqual(entry(self, self.w)[0].read_bytes(), self.bytes)
        report = last_report(self.w)
        self.assertEqual(floor_line(report), f"{name} ({rev(self.w.repo, 'base')[:7]}) against itself: 2 pairs, cached, "
                                             f"computed {self.entry['computed_at']}.")
        self.assertIn("\n- cost_usd: 0.40\n", report)

    def test_the_same_command(self):
        """@ac(WF-103:AC-02)"""
        self.check()

    def test_what_does_not_shape_a_trial_of_the_base(self):
        """@ac(WF-103:AC-02)"""
        commit(self.w, TIP)
        self.check()
        self.check("--auth", "api-key")
        self.check("--run-cap", "40")
        self.check(checks={"t3:checksum": "another"})  # quick takes the first two tasks

    def test_another_name_of_the_same_commit(self):
        """@ac(WF-103:AC-02)"""
        subprocess.run([*GIT, "-C", str(self.w.repo), "branch", "v9", "base"], check=True)
        self.check(base="v9", name="v9")


if __name__ == "__main__":
    unittest.main()
