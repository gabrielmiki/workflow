"""tools/module_view.py: docs/architecture.md matches the harness's imports, and every module has a layer.

Run from the repository root: ``python3 -m unittest discover -s tests``.
"""

import contextlib
import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import module_view  # noqa: E402


class ModuleViewCase(unittest.TestCase):
    def test_every_module_has_a_layer(self):
        self.assertEqual(module_view.check_layers(module_view.modules()), [])

    def test_architecture_doc_is_current(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = module_view.main(["--check"])
        self.assertEqual(rc, 0, err.getvalue() + "Run: python3 tools/module_view.py")


if __name__ == "__main__":
    unittest.main()
