import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import support  # noqa: F401  (puts bin/ on the path)

from core.tools import proc

PY = sys.executable


class Run(unittest.TestCase):
    def test_output_is_kept_apart_and_rc_is_returned(self):
        r = proc.run([PY, "-c", "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"])
        self.assertEqual((r.rc, r.stdout, r.stderr, r.out), (3, "out\n", "err\n", "out\nerr\n"))
        self.assertFalse(r.timed_out or r.missing)

    def test_input_reaches_stdin(self):
        self.assertEqual(proc.run([PY, "-c", "import sys; print(sys.stdin.read().upper())"], input="hi").stdout, "HI\n")

    def test_a_timeout_is_flagged_not_raised(self):
        r = proc.run([PY, "-c", "import time; time.sleep(5)"], timeout=0.2)
        self.assertEqual(r.rc, 124)
        self.assertTrue(r.timed_out)

    def test_a_program_exiting_124_is_not_a_timeout(self):
        self.assertFalse(proc.run([PY, "-c", "raise SystemExit(124)"]).timed_out)

    def test_a_missing_program_is_flagged_not_raised(self):
        r = proc.run(["harness-no-such-program-xyz"])
        self.assertEqual(r.rc, 127)
        self.assertTrue(r.missing)

    def test_env_adds_to_the_inherited_environment(self):
        probe = "import os; print(os.environ.get('HARNESS_T_ADDED'), 'PATH' in os.environ)"
        self.assertEqual(proc.run([PY, "-c", probe], env={"HARNESS_T_ADDED": "1"}).stdout, "1 True\n")

    def test_clean_env_replaces_it(self):
        probe = "import os; print(os.environ.get('HARNESS_T_ADDED'), 'PATH' in os.environ)"
        self.assertEqual(proc.run([PY, "-c", probe], clean_env={"HARNESS_T_ADDED": "1"}).stdout, "1 False\n")

    def test_env_and_clean_env_together_are_refused(self):
        with self.assertRaises(ValueError):
            proc.run([PY, "-c", "pass"], env={"A": "1"}, clean_env={"B": "2"})

    def test_git_takes_a_timeout(self):
        rc, out = proc.git(os.getcwd(), "--version", timeout=30)
        self.assertEqual(rc, 0)
        self.assertIn("git version", out)

    def test_commits_lists_each_commit_with_its_author_date_and_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            def git(*args, date=None):
                env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
                if date:
                    env["GIT_AUTHOR_DATE"] = date
                subprocess.run(["git", *args], cwd=tmp, env=env, check=True, capture_output=True)
            git("init", "-q", "-b", "main")
            git("commit", "-q", "--allow-empty", "-m", "base")
            git("checkout", "-q", "-b", "work")
            for name, date in (("a.py", "2020-01-01T00:00:00+00:00"), ("b.md", "2021-01-01T00:00:00+00:00")):
                Path(tmp, name).write_text("x\n")
                git("add", name)
                git("commit", "-q", "-m", name, date=date)
            got = proc.commits(Path(tmp), "main")
            self.assertEqual([(at.year, files) for at, files in got], [(2021, ["b.md"]), (2020, ["a.py"])])
            with self.assertRaises(proc.GitError):
                proc.commits(Path(tmp), "no-such-base")


if __name__ == "__main__":
    unittest.main()
