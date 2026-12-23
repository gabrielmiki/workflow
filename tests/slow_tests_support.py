"""Shared by the WF-169 tests (tools/slow_tests.py): made-up test folders, and the script run as a subprocess.

Not a test module (``unittest discover`` collects only ``test*.py``). Every fixture folder is built under a fresh
temporary directory, never under ``tests/``, so the real suite never collects it. The script is run as a subprocess,
so the tests see only what a user sees: the exit code, stdout and stderr.
"""

import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "slow_tests.py"
MODULE = "test_fixture"
CLASS = "Fixture"
LINE = re.compile(r"^(\d+\.\d{2})s  (\S+)$")


def test_id(name: str) -> str:
    """The id unittest gives ``name`` in the fixture module, discovered with the folder as its top-level directory."""
    return f"{MODULE}.{CLASS}.{name}"


class Case(unittest.TestCase):

    def folder(self, **tests: str) -> Path:
        """A fresh folder holding ``test_fixture.py``: one ``Fixture`` class with a method per keyword, its value the
        method body (dedented; ``time``, ``Path`` and ``__file__`` are in reach)."""
        tmp = Path(tempfile.mkdtemp(prefix="wf169-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        methods = "".join(f"    def {name}(self):\n{textwrap.indent(textwrap.dedent(body).strip(), ' ' * 8)}\n\n"
                          for name, body in tests.items())
        source = f"import time\nimport unittest\nfrom pathlib import Path\n\n\nclass {CLASS}(unittest.TestCase):\n{methods}"
        (tmp / f"{MODULE}.py").write_text(source)
        return tmp

    def run_script(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, timeout=60)

    def timing_lines(self, stdout: str) -> list[tuple[float, str]]:
        """Every stdout line, each required to match ``LINE``; returns ``(seconds, test id)`` pairs in order."""
        pairs = []
        for line in stdout.splitlines():
            match = LINE.match(line)
            self.assertIsNotNone(match, f"not a timing line: {line!r}\nstdout:\n{stdout}")
            pairs.append((float(match.group(1)), match.group(2)))
        return pairs
