"""WF-98 AC-01: the harness is installed at the ref, unmodified.  @ac(WF-98:AC-01)"""

import json
import tempfile
import unittest
from pathlib import Path

from bench_harness_support import (real_trial, HARNESS_AGENT, SENTINEL, TASK, RecordingEnv, harness_json,
                                   host_rev, run_steps)
from bench_smoke_support import require_docker


class InstalledAtTheRef(unittest.TestCase):
    def test_a_real_trial_at_v1_0_installs_v1_0s_harness_unmodified(self):
        """@ac(WF-98:AC-01)"""
        require_docker(self)
        commit = host_rev("v1.0^{commit}")
        self.assertIsNotNone(commit, "tag v1.0 is missing here: run `git fetch --tags`")
        tmp = tempfile.TemporaryDirectory(prefix="wf98-")
        self.addCleanup(tmp.cleanup)
        t = real_trial(self, {"ref": "v1.0", "task_dir": str(TASK.resolve()), "mode": "no-model"}, tmp.name)
        self.assertIsNone(t.error)
        record = json.loads((t.trial_dir / "agent" / "harness.json").read_text())
        self.assertEqual(record["ref"], "v1.0")
        self.assertEqual(record["commit"], commit)
        self.assertEqual(record["mode"], "no-model")
        self.assertEqual(record["harness_tree"], host_rev("v1.0:template/.harness/bin"))

    def test_the_recorded_tree_is_the_containers_answer(self):
        """@ac(WF-98:AC-01) The host never computes it: a sentinel from the container comes back."""
        env = RecordingEnv()
        logs, err = run_steps(self, env)
        self.assertIsNone(err)
        record = harness_json(logs)
        self.assertIsNotNone(record, "no harness.json written")
        self.assertEqual(record["harness_tree"], SENTINEL)
        self.assertEqual(record["ref"], "HEAD")
        self.assertEqual(record["commit"], host_rev("HEAD^{commit}"))


if __name__ == "__main__":
    unittest.main()
