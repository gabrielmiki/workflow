"""WF-102 AC-08: an interrupted stop still ends Harbor."""

import json
import os
import signal
import threading
import time
import unittest

from bench_ab_support import TOKENS, ab_mod, argv, ctrl_c, rev, run, the_run, world
from bench_record_support import holding


class SecondInterrupt(unittest.TestCase):
    def test_a_second_ctrl_c_during_the_grace_wait_kills_harbor_and_removes_the_trial(self):
        """@ac(WF-102:AC-08)  TERM_GRACE stays at its 60 s: only the second interrupt can end the wait."""
        ab_mod(self)
        w = world(self, tasks=("t1",))
        logs = w.tmp / "logs"
        pidfile, term = logs / "child.pid", logs / "term"
        knob = {"pidfile": str(pidfile), "after": 6, "term": str(term)}
        (logs / "plan.json").write_text(json.dumps({"t1:model:" + rev(w.repo, "base"): {"linger": knob}}))
        begin = time.monotonic()
        interrupt = ctrl_c(self)

        def until(path):
            end = time.monotonic() + 40
            while not path.is_file() and time.monotonic() < end:
                time.sleep(0.05)
            return path.is_file()

        def interrupt_twice():
            if until(pidfile):
                interrupt()
                if until(term):
                    time.sleep(0.3)
                    interrupt()

        threading.Thread(target=interrupt_twice, daemon=True).start()
        with self.assertRaises(KeyboardInterrupt):
            run(self, w, argv(w))
        took = time.monotonic() - begin
        self.assertTrue(term.is_file(), "Harbor never got SIGTERM, so the wait was not interrupted")
        self.assertLess(took, 40)
        child = int(pidfile.read_text())
        alive = True
        end = time.monotonic() + 5
        while alive and time.monotonic() < end:
            try:
                os.kill(child, 0)
                time.sleep(0.1)
            except ProcessLookupError:
                alive = False
        if alive:  # never leave the fake behind, whatever the test says
            os.killpg(os.getpgid(child), signal.SIGKILL)
        self.assertFalse(alive, "Harbor's process group outlived the second interrupt")
        time.sleep(max(0.0, begin + took + 7 - time.monotonic()))  # past the escaped writer's 6 s
        run_dir = the_run(self, w)
        jobs = run_dir / "jobs" / "01-a-t1-r1"
        self.assertEqual(list(jobs.iterdir()) if jobs.exists() else [], [])
        for value in TOKENS.values():
            self.assertEqual(holding(run_dir, value), [])


if __name__ == "__main__":
    unittest.main()
