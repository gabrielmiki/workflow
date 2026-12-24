"""WF-172 AC-02: every verb but ``selftest`` keeps the bench helper's 300 s timeout."""

import subprocess
import unittest
from unittest import mock

import bench_harness_support


class OtherVerbs(unittest.TestCase):
    def test_other_verbs_keep_300_seconds(self):
        """@ac(WF-172:AC-02)"""
        for args in (("config",), ("cycle", "--preflight-only")):
            with self.subTest(args=args):
                calls = []

                def record(argv, **kwargs):
                    calls.append((argv, kwargs))
                    return subprocess.CompletedProcess(argv, 0, "", "")

                with mock.patch.object(bench_harness_support.subprocess, "run", record):
                    bench_harness_support.h("/nowhere", *args)
                self.assertEqual(len(calls), 1, calls)
                argv, kwargs = calls[0]
                self.assertEqual(argv[-len(args):], list(args))
                self.assertEqual(kwargs.get("timeout"), 300)


if __name__ == "__main__":
    unittest.main()
