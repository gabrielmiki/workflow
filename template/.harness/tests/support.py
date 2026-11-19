"""Shared fixture: a throwaway repo with its own config.toml. Stdlib unittest only."""

from __future__ import annotations

import shutil
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "bin"
if str(BIN) not in sys.path:
    sys.path.insert(0, str(BIN))

import config  # noqa: E402

CONFIG = textwrap.dedent(
    """
    [project]
    name           = "toy"
    ticket_pattern = 'T-\\d+'

    [areas.core]
    paths = ["src/**"]
    loop  = "tdd"

    [areas.ops]
    paths  = ["ops/**"]
    loop   = "verify-only"
    verify = ["echo ok"]

    [paths]
    foundation          = ["AGENTS.md", "CLAUDE.md", "pyproject.toml", "docs/adr/**"]
    always_allow        = ["work/handoffs/**", "work/retros/**"]
    extra_harness_paths = ["scripts/check.sh"]

    [runtime]
    probe = "echo probe"

    [permissions]
    deny  = ["git push --force", "gh pr merge"]
    allow = ["make"]
    """
)


class RepoCase(unittest.TestCase):
    """Each test gets a fresh repo at ``self.root`` and a loaded ``self.cfg``."""

    config_text = CONFIG

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="harness-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.write(".harness/config.toml", self.config_text)
        self.cfg = config.load(self.root)

    def write(self, rel: str, text: str = "") -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path
