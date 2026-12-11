"""WF-97 AC-03: an agent listing its container sees no hidden test (real Harbor)."""

import unittest

from bench_smoke_support import TASK, require_docker, smoke, trial


class HiddenTestsAreHidden(unittest.TestCase):
    def test_the_listing_agent_sees_the_app_and_no_hidden_path(self):
        """@ac(WF-97:AC-03)"""
        require_docker(self)
        t = trial(self, smoke.LIST_AGENT)
        self.assertIsNone(t.error, t.error)
        listing = (t.trial_dir / "agent" / "files.txt").read_text().splitlines()
        self.assertIn("/app/wordfreq.py", listing)
        # the listing covers the whole root, not only /app: otherwise "no /tests" proves nothing
        self.assertIn("/etc/passwd", listing)
        self.assertIn("/usr/local/bin/python3", listing)
        self.assertFalse([p for p in listing if p.startswith(("/proc/", "/sys/", "/dev/"))])
        self.assertEqual(smoke.hidden_paths(TASK, listing), [])


class HiddenPathRule(unittest.TestCase):
    """The rule the listing is judged by, on a known listing (no Docker)."""

    def test_paths_under_tests_and_hidden_file_names_are_hidden_but_test_sh_elsewhere_is_not(self):
        """@ac(WF-97:AC-03)"""
        listing = ["/app/wordfreq.py", "/tests", "/tests/x.txt", "/app/test_wordfreq_hidden.py",
                   "/usr/share/doc/test.sh", "/testsuite/a"]
        self.assertEqual(smoke.hidden_paths(TASK, listing),
                         ["/tests", "/tests/x.txt", "/app/test_wordfreq_hidden.py"])


if __name__ == "__main__":
    unittest.main()
