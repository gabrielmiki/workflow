"""WF-98 AC-03: the task config uses the fake reviewer.  @ac(WF-98:AC-03)"""

import subprocess
import unittest

from bench_harness_support import (GIT, ROOT, TASK, RecordingEnv, h, run_steps, scratch_install,
                                   trial_mod, validate_single_review)


def _rev(repo, spec):
    return subprocess.run(["git", "-C", str(repo), "rev-parse", spec], capture_output=True,
                          text=True, check=True).stdout.strip()


class FakeReviewer(unittest.TestCase):
    def setUp(self):
        self.repo = scratch_install(self, "HEAD")
        (self.repo / "NOTE.md").write_text("a change to review\n")
        subprocess.run([*GIT, "-C", str(self.repo), "add", "NOTE.md"], check=True)
        subprocess.run([*GIT, "-C", str(self.repo), "commit", "-qm", "a change"], check=True)
        self.head = _rev(self.repo, "HEAD")  # the test's own reading, not the reviewer's
        self.previous = _rev(self.repo, "HEAD~1")

    def test_h_config_passes_and_the_reviewer_returns_zero_valid_findings(self):
        """@ac(WF-98:AC-03)"""
        p = h(self.repo, "config")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        out = validate_single_review(self, self.repo, self.head, self.head)
        self.assertEqual(out["data"]["findings"], [])
        self.assertIs(out["data"]["review_complete"], True)
        self.assertEqual(out["data"]["reviewed_sha"], self.head)
        self.assertEqual(out["problems"], [])

    def test_the_validation_in_use_rejects_another_head(self):
        """@ac(WF-98:AC-03) The check is live: the same output against the previous commit fails."""
        out = validate_single_review(self, self.repo, self.head, self.previous)
        self.assertTrue([p for p in out["problems"] if "reviewed_sha" in p and "is not" in p], out["problems"])



class ReviewerReachesTheContainer(unittest.TestCase):
    def test_the_fake_reviewer_and_the_config_are_uploaded_where_the_config_says(self):
        """@ac(WF-98:AC-03) The reviewer the config names is the one the agent puts there."""
        mod = trial_mod(self)
        env = RecordingEnv()
        _, err = run_steps(self, env)
        self.assertIsNone(err)
        files = {dst: blob for kind, dst, blob in env.uploads() if kind == "upload_file"}
        self.assertEqual(files.get(mod.REVIEWER_TARGET), (ROOT / "bench" / "fake_reviewer.py").read_bytes())
        config = files.get(mod.CONFIG_TARGET)
        self.assertEqual(config, (TASK / "harness.toml").read_bytes())
        self.assertIn(mod.REVIEWER_TARGET.encode(), config)


if __name__ == "__main__":
    unittest.main()
