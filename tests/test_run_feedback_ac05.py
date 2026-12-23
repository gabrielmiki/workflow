"""WF-165 AC-05: parallel savers get distinct, consecutive ids, under the run folder's lock."""

import fcntl
import json
import os
import subprocess
import sys
import time
import unittest

from run_feedback_support import SCRIPT, Case, items

COPIES = 8


class Lock(Case):
    def test_eight_savers_wait_for_the_lock_then_get_fb01_to_fb08(self):
        """@ac(WF-165:AC-05)"""
        # One unlocked save on another record sets the window: W = max(3 s, 10 x that save).
        self.make_record("timing")
        start = time.monotonic()
        self.save_ok("timing", run="timing")
        window = max(3.0, 10 * (time.monotonic() - start))

        texts = [f"saver {k}: own words {k * 7}  " for k in range(COPIES)]
        fd = os.open(self.record, os.O_RDONLY)
        released = False
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            procs = [subprocess.Popen([sys.executable, str(SCRIPT), *self.argv(t)], stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE) for t in texts]
            self.addCleanup(lambda: [p.kill() for p in procs if p.poll() is None])
            deadline = time.monotonic() + window
            while time.monotonic() < deadline:
                self.assertFalse((self.record / "feedback.md").exists(), "feedback.md appeared while the lock was held")
                time.sleep(0.05)
            fcntl.flock(fd, fcntl.LOCK_UN)
            released = True
        finally:
            if not released:
                fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

        receipts = []
        for proc in procs:
            out, err = proc.communicate(timeout=60)
            self.assertEqual(proc.returncode, 0, err.decode(errors="replace"))
            receipts.append(json.loads(out))
        found = items(self.feedback())
        self.assertEqual(sorted(i for i, _, _, _ in found), [f"FB-{n:02d}" for n in range(1, COPIES + 1)])
        by_id = {i: text for i, _, _, text in found}
        for text, receipt in zip(texts, receipts):
            self.assertEqual(by_id[receipt["item_id"]], text.encode(), receipt["item_id"])


if __name__ == "__main__":
    unittest.main()
