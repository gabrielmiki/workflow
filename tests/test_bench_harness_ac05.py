"""WF-98 AC-05: no-model mode runs end to end without auth.  @ac(WF-98:AC-05)"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bench_harness_support import real_trial, HARNESS_AGENT, TASK, host_rev
from bench_smoke_support import require_docker

AUTH = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")


class NoModelEndToEnd(unittest.TestCase):
    def test_no_model_mode_passes_the_hidden_tests_with_no_credential(self):
        """@ac(WF-98:AC-05)"""
        require_docker(self)
        tmp = tempfile.TemporaryDirectory(prefix="wf98-")
        self.addCleanup(tmp.cleanup)
        clean = {k: v for k, v in os.environ.items() if k not in AUTH}
        with mock.patch.dict(os.environ, clean, clear=True):
            self.assertFalse([k for k in AUTH if k in os.environ])
            t = real_trial(self, {"ref": "HEAD", "task_dir": str(TASK.resolve()), "mode": "no-model"}, tmp.name)
        self.assertIsNone(t.error)
        self.assertEqual(t.reward, 1.0)
        record = json.loads((t.trial_dir / "agent" / "harness.json").read_text())
        self.assertEqual(record, {"ref": "HEAD", "commit": host_rev("HEAD^{commit}"),
                                  "harness_tree": host_rev("HEAD:template/.harness/bin"),
                                  "mode": "no-model", "preflight_exit": 0, "cycle_exit": None})


if __name__ == "__main__":
    unittest.main()
