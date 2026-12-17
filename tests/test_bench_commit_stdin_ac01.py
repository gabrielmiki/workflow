"""WF-158 AC-01: the fake git and gh tell a child's stdin, without a /proc path (macOS has no /proc)."""

import os
import subprocess
import unittest

import bench_commit_support as support
from bench_commit_support import commit_world, tool_records


def close_stdin():
    try:
        os.close(0)
    except OSError:  # already closed: what the child is meant to find
        pass


def stdin_of(case, w, tool, kind):
    """The ``stdin`` field the fake ``tool`` logged for one run with its standard input ``kind``."""
    fake = str(w.gh) if tool == "gh" else str(w.tmp / "shim" / "git")
    before = len(tool_records(w, tool))
    kw = {"devnull": {"stdin": subprocess.DEVNULL}, "pipe": {"input": ""},
          "closed": {"stdin": None, "preexec_fn": close_stdin}}[kind]
    p = subprocess.run([fake, "--version"], env={**w.environ, "PATH": os.environ["PATH"]}, capture_output=True, text=True, **kw)
    case.assertEqual(p.returncode, 0, p.stderr)
    made = tool_records(w, tool)[before:]
    case.assertEqual(len(made), 1, made)
    return made[0]["stdin"]


class TheFakes(unittest.TestCase):
    def test_the_fakes_tell_dev_null_from_a_pipe(self):
        """@ac(WF-158:AC-01)"""
        w = commit_world(self)
        for tool in ("git", "gh"):
            with self.subTest(tool):
                self.assertEqual(stdin_of(self, w, tool, "devnull"), "/dev/null")
                self.assertNotIn(stdin_of(self, w, tool, "pipe"), ("/dev/null", "closed"))

    def test_the_fakes_tell_a_closed_stdin(self):
        """@ac(WF-158:AC-01)"""
        w = commit_world(self)
        for tool in ("git", "gh"):
            with self.subTest(tool):
                self.assertEqual(stdin_of(self, w, tool, "closed"), "closed")

    def test_the_fakes_read_no_proc_path(self):
        """@ac(WF-158:AC-01)"""
        self.assertNotIn("/proc", support.TOLD)


if __name__ == "__main__":
    unittest.main()
