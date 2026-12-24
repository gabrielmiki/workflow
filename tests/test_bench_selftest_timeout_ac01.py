"""WF-172 AC-01: the bench helper gives the installed ``h selftest`` its own, longer timeout."""

import subprocess
import unittest
from unittest import mock

import bench_harness_support


class SelftestTimeout(unittest.TestCase):
    def test_selftest_gets_the_selftest_timeout(self):
        """@ac(WF-172:AC-01)"""
        calls = []

        def record(argv, **kwargs):
            calls.append((argv, kwargs))
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch.object(bench_harness_support.subprocess, "run", record):
            bench_harness_support.h("/nowhere", "selftest")
        self.assertEqual(len(calls), 1, calls)
        argv, kwargs = calls[0]
        self.assertEqual(argv[-2:], [".harness/bin/h", "selftest"])
        self.assertEqual(getattr(bench_harness_support, "SELFTEST_TIMEOUT", None), 1800)
        self.assertEqual(kwargs.get("timeout"), 1800)


if __name__ == "__main__":
    unittest.main()
