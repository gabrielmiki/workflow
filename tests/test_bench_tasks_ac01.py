"""WF-104 AC-01: the bug-fix task's reference passes its hidden tests and its start fails them."""

import re
import subprocess
import sys
import unittest

from bench_tasks_support import BUG, edit, failed, failed_in, hidden, named, project, real_trial, solved, task, temp, visible

DIFFERENCE = "    return minutes(end) - minutes(start)\n"


class WithoutDocker(unittest.TestCase):
    def test_the_reference_passes_the_hidden_tests_and_the_projects_own(self):
        """@ac(WF-104:AC-01)"""
        app = solved(self, BUG)
        self.assertEqual(failed(hidden(self, BUG, app)), [])
        self.assertEqual(visible(app).returncode, 0)

    def test_the_start_fails_every_night_test_and_only_those(self):
        """@ac(WF-104:AC-01)"""
        app = project(self, BUG)
        seen = hidden(self, BUG, app)
        self.assertEqual(failed(seen), named(seen, "test_night_"))
        self.assertTrue(named(seen, "test_night_"))
        self.assertTrue(named(seen, "test_unchanged_"))
        own = visible(app)
        self.assertEqual(own.returncode, 0, own.stderr)
        self.assertIn("Ran 2 tests", own.stderr)

    def test_the_instructions_reproduction_is_true(self):
        """@ac(WF-104:AC-01)"""
        text = (task(self, BUG) / "instruction.md").read_text()
        log = re.findall(r"^    (\d{4}-.*)$", text, re.M)
        self.assertEqual(len(log), 2)
        said = re.search(r"prints `(.+?)`\. It should print `(.+?)`\.", text)
        self.assertEqual(said.groups(), ("backup -23:45", "backup 1:45"))
        night = temp(self) / "night.txt"
        night.write_text("\n".join(log) + "\n")
        for app, want in ((project(self, BUG), said[1]), (solved(self, BUG), said[2])):
            p = subprocess.run([sys.executable, "worklog.py", str(night)], cwd=app, capture_output=True, text=True)
            self.assertEqual(p.stdout, want + "\n", p.stderr)

    def test_a_fix_only_in_the_totals_fails_on_the_longest_entry(self):
        """@ac(WF-104:AC-01)"""
        app = project(self, BUG)
        edit(self, app / "worklog.py", "+ length(entry)", "+ length(entry) % 1440")
        self.assertEqual(failed(hidden(self, BUG, app)), ["test_night_the_longest_entry"])

    def test_an_empty_entry_counted_as_a_day_fails(self):
        """@ac(WF-104:AC-01)"""
        app = project(self, BUG)
        edit(self, app / "worklog.py", DIFFERENCE,
             "    mins = minutes(end) - minutes(start)\n    return mins + 1440 if mins <= 0 else mins\n")
        self.assertEqual(failed(hidden(self, BUG, app)), ["test_unchanged_entry_that_ends_when_it_starts"])


class RealTrials(unittest.TestCase):
    def test_the_reference_has_reward_1(self):
        """@ac(WF-104:AC-01)"""
        self.assertEqual(real_trial(self, task(self, BUG), "oracle").reward, 1.0)

    def test_the_start_has_reward_0(self):
        """@ac(WF-104:AC-01)"""
        t = real_trial(self, task(self, BUG), "nop")
        self.assertEqual(t.reward, 0.0)
        self.assertTrue(failed_in(t))
        self.assertEqual([n for n in failed_in(t) if not n.startswith("test_night_")], [])


if __name__ == "__main__":
    unittest.main()
