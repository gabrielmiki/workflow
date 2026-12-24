"""WF-172 AC-03: a selftest that outlives ``SELFTEST_TIMEOUT`` still fails, naming the call."""

import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import bench_harness_support


class HungSelftest(unittest.TestCase):
    def test_a_hung_selftest_times_out(self):
        """@ac(WF-172:AC-03)"""
        self.assertTrue(hasattr(bench_harness_support, "SELFTEST_TIMEOUT"),
                        "bench_harness_support.SELFTEST_TIMEOUT is not defined")
        repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, repo, ignore_errors=True)
        (repo / ".harness" / "bin").mkdir(parents=True)
        (repo / ".harness" / "bin" / "h").write_text("import time\ntime.sleep(20)\n")
        start = time.monotonic()
        with mock.patch.object(bench_harness_support, "SELFTEST_TIMEOUT", 1):
            with self.assertRaises(subprocess.TimeoutExpired) as caught:
                bench_harness_support.h(repo, "selftest")
        self.assertLess(time.monotonic() - start, 10)
        self.assertIn(".harness/bin/h", caught.exception.cmd)
        self.assertIn("selftest", caught.exception.cmd)
        self.assertIn("timed out after 1 seconds", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
