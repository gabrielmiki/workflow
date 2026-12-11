"""WF-98 AC-09: real trials run only when asked (WF-97 FU-3).  @ac(WF-98:AC-09)"""

import os
import unittest
from unittest import mock

import bench_smoke_support

# (Docker present?, flags, outcome)
ROWS = [
    (True, {}, "skip"),
    (True, {"BENCH_TRIALS": "1"}, "run"),
    (False, {"BENCH_TRIALS": "1"}, "skip"),
    (False, {"BENCH_REQUIRE_DOCKER": "1"}, "fail"),
    (True, {"BENCH_REQUIRE_DOCKER": "1"}, "run"),
]


def _probe():
    """A throwaway case that only calls the rule; built here so discovery never collects it."""
    class Probe(unittest.TestCase):
        def runTest(self):
            bench_smoke_support.require_docker(self)
    return Probe()


class OptIn(unittest.TestCase):
    def test_real_trials_run_only_when_asked(self):
        """@ac(WF-98:AC-09)"""
        for docker, flags, outcome in ROWS:
            with self.subTest(docker=docker, flags=flags):
                env = {k: v for k, v in os.environ.items() if k not in ("BENCH_TRIALS", "BENCH_REQUIRE_DOCKER")}
                env.update(flags)
                missing = None if docker else "docker is not on the PATH"
                with mock.patch.dict(os.environ, env, clear=True), \
                        mock.patch.object(bench_smoke_support, "_docker_missing", return_value=missing):
                    result = unittest.TestResult()
                    _probe().run(result)
                got = "skip" if result.skipped else "fail" if result.failures or result.errors else "run"
                self.assertEqual(got, outcome)


if __name__ == "__main__":
    unittest.main()
