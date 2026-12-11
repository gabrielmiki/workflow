"""WF-97 AC-02: the starting repository fails the hidden tests, on the new feature only (real Harbor)."""

import re
import unittest

from bench_smoke_support import require_docker, trial

UNCHANGED_OK = re.compile(r"^test_counts_unchanged .*\.\.\. ok$", re.M)
TOP_FAILED = re.compile(r"^test_top_\w+ .*\.\.\. (FAIL|ERROR)$", re.M)
TOP_OK = re.compile(r"^test_top_\w+ .*\.\.\. ok$", re.M)


class StartingRepositoryFails(unittest.TestCase):
    def test_the_nop_trial_has_reward_0_and_fails_only_the_top_tests(self):
        """@ac(WF-97:AC-02)"""
        require_docker(self)
        t = trial(self, "nop")
        self.assertIsNone(t.error, t.error)
        self.assertEqual(t.reward, 0.0)
        stdout = t.trial_dir / "verifier" / "test-stdout.txt"
        self.assertTrue(stdout.is_file(), f"no {stdout}")
        out = stdout.read_text()
        self.assertRegex(out, UNCHANGED_OK, "the existing behaviour should pass")
        self.assertRegex(out, TOP_FAILED, "no --top test failed")
        self.assertNotRegex(out, TOP_OK, "a --top test passed on the starting repository")


if __name__ == "__main__":
    unittest.main()
