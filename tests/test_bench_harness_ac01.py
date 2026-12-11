"""WF-98 AC-01: the harness is installed at the ref, unmodified.  @ac(WF-98:AC-01)"""

import asyncio
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from bench_harness_support import (INSTRUCTION, trial_mod, real_trial, HARNESS_AGENT, SENTINEL, TASK, RecordingEnv, harness_json,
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


class HostStepsDoNotBlock(unittest.TestCase):
    def test_other_trials_progress_while_the_host_exports_the_ref(self):
        """@ac(WF-98:AC-01) Review F-03: resolving and exporting the ref on the host must not stall
        the event loop Harbor runs its concurrent trials on."""
        mod = trial_mod(self)
        real = subprocess.run

        def slow(*args, **kwargs):
            time.sleep(0.2)
            return real(*args, **kwargs)

        async def scenario(logs):
            ticks = 0

            async def ticker():
                nonlocal ticks
                while True:
                    await asyncio.sleep(0.02)
                    ticks += 1

            other = asyncio.create_task(ticker())
            await mod.run(RecordingEnv(), INSTRUCTION, ref="HEAD", task_dir=TASK, mode="no-model",
                          model=None, logs_dir=logs)
            other.cancel()
            return ticks

        with tempfile.TemporaryDirectory() as logs, mock.patch.object(mod.subprocess, "run", slow):
            ticks = asyncio.run(scenario(logs))
        self.assertGreaterEqual(ticks, 10, "the other coroutine never ran while the host steps did")


if __name__ == "__main__":
    unittest.main()
