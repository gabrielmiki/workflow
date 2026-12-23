"""WF-168 AC-05: the module view describes ``tools/`` correctly.

``--check`` regenerates the views from ``REPO_TREE``, so it cannot see a file the line leaves out: the pin reads the
line itself against ``git ls-files``.
"""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import module_view  # noqa: E402


class ToolsLine(unittest.TestCase):
    def test_the_tools_line_names_every_tracked_tool_and_the_check_passes(self):
        """@ac(WF-168:AC-05)"""
        listed = subprocess.run(["git", "ls-files", "-z", "tools/*.py"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        tools = [Path(name).name for name in listed.stdout.split("\0") if name]
        self.assertIn("run_capture.py", tools)
        line = dict(module_view.REPO_TREE)["tools/"]
        for name in tools:
            with self.subTest(name):
                self.assertIn(f"`{name}`", line)
        doc = (ROOT / "docs" / "architecture-implementation.md").read_text(encoding="utf-8")
        self.assertIn(f"| `tools/` | {line} |", doc)
        p = subprocess.run([sys.executable, str(ROOT / "tools" / "module_view.py"), "--check"], cwd=ROOT,
                           capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), "module_view --check")


if __name__ == "__main__":
    unittest.main()
