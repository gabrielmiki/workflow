"""WF-98 AC-06: a bad ref ends the trial before any container command.  @ac(WF-98:AC-06)"""

import tempfile
import unittest
from pathlib import Path

from bench_harness_support import real_trial, HARNESS_AGENT, TASK, RecordingEnv, host_git, run_steps
from bench_smoke_support import require_docker


def _first_commit():
    return host_git("rev-list", "--max-parents=0", "HEAD").stdout.split()[0]


class BadRef(unittest.TestCase):
    def test_a_bad_ref_is_refused_naming_it_with_nothing_sent(self):
        """@ac(WF-98:AC-06)"""
        tmp = tempfile.TemporaryDirectory(prefix="wf98-")
        self.addCleanup(tmp.cleanup)
        target = Path(tmp.name) / "x"
        first = _first_commit()
        self.assertNotEqual(host_git("cat-file", "-e", f"{first}:install.py").returncode, 0,
                            "precondition: the first commit has no install.py")
        rows = (("no-such-ref", "does not exist"), (f"--output={target}", "not a ref name"),
                (first, "has no install.py"))
        for ref, why in rows:
            with self.subTest(ref=ref):
                env = RecordingEnv()
                _, err = run_steps(self, env, ref=ref)
                self.assertIsNotNone(err)
                self.assertIn(ref, str(err))
                self.assertIn(why, str(err))
                self.assertEqual(env.calls, [])
        self.assertFalse(target.exists(), "an option-like ref reached git on the host")

    def test_a_real_trial_with_a_missing_ref_ends_as_error(self):
        """@ac(WF-98:AC-06)"""
        require_docker(self)
        tmp = tempfile.TemporaryDirectory(prefix="wf98-")
        self.addCleanup(tmp.cleanup)
        t = real_trial(self, {"ref": "no-such-ref", "task_dir": str(TASK.resolve()), "mode": "no-model"}, tmp.name)
        self.assertIsNotNone(t.error)
        self.assertIn("no-such-ref", t.error)
        self.assertNotEqual(t.reward, 1.0)


if __name__ == "__main__":
    unittest.main()
