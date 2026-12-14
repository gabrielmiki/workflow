"""WF-105 AC-05: smoke covers the five core tasks, and quick still runs the two it ran."""

import os
import subprocess
import sys
import unittest

from bench_tasks_support import BUG, PLAIN, READINGS, ROOT, RUNTIME, SCOPE, TASKS, require_docker, smoke, temp

from bench import ab


class TheSuite(unittest.TestCase):
    def test_it_has_the_five_core_tasks(self):
        """@ac(WF-105:AC-05)"""
        self.assertEqual([t.name for t in smoke.tasks(TASKS)], [BUG, PLAIN, RUNTIME, SCOPE, READINGS])

    def test_quick_runs_the_two_it_ran(self):
        """@ac(WF-105:AC-05)"""
        count, _ = ab.LEVELS["quick"]
        self.assertEqual([t.name for t in smoke.tasks(TASKS)[:count]], [BUG, PLAIN])


class RealSmoke(unittest.TestCase):
    def test_smoke_passes_on_all_five(self):
        """@ac(WF-105:AC-05)"""
        require_docker(self)
        p = subprocess.run([sys.executable, "bench/smoke.py", "--jobs-dir", str(temp(self))], cwd=ROOT, env=dict(os.environ),
                           capture_output=True, text=True, timeout=1800)
        self.assertEqual((p.returncode, p.stdout.splitlines()[-1:]), (0, ["smoke: 5 task(s), 0 failed expectation(s)"]),
                         p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
