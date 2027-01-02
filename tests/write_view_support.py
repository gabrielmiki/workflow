"""Shared by the WF-183 tests (system-sketch write_view.py): a board filled from the real template, and the script
run as a subprocess.

Not a test module (``unittest discover`` collects only ``test*.py``). The board is built from
``assets/board-template.html`` itself, so the tests see the shape the skill produces, header comment included. Every
file is written under a fresh temporary directory; the tests see only the exit code and the view file written.
"""

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "template" / ".claude" / "skills" / "system-sketch"
SCRIPT = SKILL / "scripts" / "write_view.py"
TEMPLATE = SKILL / "assets" / "board-template.html"
FENCE = re.compile(r"^```mermaid\n(.*?)\n```$", re.S | re.M)


class Case(unittest.TestCase):

    def write_view(self, mermaid: str, *image: str) -> tuple[subprocess.CompletedProcess, str]:
        """Fills the template (``{"project": "Demo"}`` as data, ``mermaid`` as the block, taken as already HTML-escaped),
        runs ``write_view.py <board> <out.md> context Context "Lead." [image]`` and returns the run and the out.md text."""
        tmp = Path(tempfile.mkdtemp(prefix="wf183-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        board = tmp / "board.html"
        filled = TEMPLATE.read_text(encoding="utf-8").replace("{{DATA}}", '{"project": "Demo"}').replace("{{MERMAID}}", mermaid)
        board.write_text(filled, encoding="utf-8")
        out = tmp / "out.md"
        done = subprocess.run([sys.executable, str(SCRIPT), str(board), str(out), "context", "Context", "Lead.", *image],
                              capture_output=True, text=True, timeout=60)
        return done, out.read_text() if out.exists() else ""

    def mermaid_block(self, view: str) -> str | None:
        """The body of the view's fenced mermaid block, or None when it has none."""
        match = FENCE.search(view)
        return match.group(1) if match else None
