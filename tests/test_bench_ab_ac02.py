"""WF-101 AC-02: the versions are interleaved.  @ac(WF-101:AC-02)"""

import unittest

from bench_ab_support import TIP, ab_mod, aks, model_calls, rev, run, task_of, world, argv


class Interleaved(unittest.TestCase):
    def test_the_schedule_is_repeat_major_paired_and_alternating(self):
        """@ac(WF-101:AC-02)"""
        ab = ab_mod(self)
        got = ab.schedule(["t1", "t2"], 3)
        self.assertEqual(got, [
            ("t1", 1, "a"), ("t1", 1, "b"), ("t2", 1, "b"), ("t2", 1, "a"),
            ("t1", 2, "a"), ("t1", 2, "b"), ("t2", 2, "b"), ("t2", 2, "a"),
            ("t1", 3, "a"), ("t1", 3, "b"), ("t2", 3, "b"), ("t2", 3, "a"),
        ])

    def test_level_full_runs_every_task_three_times_in_schedule_order(self):
        """@ac(WF-101:AC-02)"""
        ab = ab_mod(self)
        w = world(self, tasks=("t1", "t2"))
        code, _, err = run(self, w, argv(w, level="full"))
        self.assertEqual(code, 0, err)
        refs = {"a": rev(w.repo, "base"), "b": rev(w.repo, TIP)}
        want = [(t, refs[s]) for t, _, s in ab.schedule(["t1", "t2"], 3)]
        self.assertEqual([(task_of(c), aks(c)["ref"]) for c in model_calls(w)], want)


if __name__ == "__main__":
    unittest.main()
