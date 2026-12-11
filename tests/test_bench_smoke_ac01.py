"""WF-97 AC-01: the plain-feature task's reference solution passes its hidden tests (real Harbor)."""

import unittest

from bench_smoke_support import require_docker, trial


class ReferenceSolutionPasses(unittest.TestCase):
    def test_the_oracle_trial_has_reward_1_and_no_error(self):
        """@ac(WF-97:AC-01)"""
        require_docker(self)
        t = trial(self, "oracle")
        self.assertIsNone(t.error, t.error)
        self.assertEqual(t.reward, 1.0)


if __name__ == "__main__":
    unittest.main()
