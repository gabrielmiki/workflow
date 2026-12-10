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

from core.records import config  # noqa: E402

REVIEW_SCHEMAS = ("review-schema.json", "lens-schema.json")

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
    test_globs          = ["**/tests/**/*.py"]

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
        for name in REVIEW_SCHEMAS:  # an install always has them; `h config` reads the categories
            self.write(f".harness/review/{name}", (BIN.parent / "review" / name).read_text(encoding="utf-8"))
        self.cfg = config.load(self.root)

    def pass_audit(self, ticket: str = "T-1", cfg=None) -> None:
        """A clean ``h audit`` at the checked-out commit: what ``in_review`` needs (ADR-0003)."""
        from core.tools import proc
        from core.records import signals

        cfg = cfg or self.cfg
        signals.emit(cfg, "run_audit", ticket, "close", {"ok": True, "report_only": False, "forced": False,
                                                          "head": proc.head(cfg.root), "findings": []})

    def write(self, rel: str, text: str = "") -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


GIT_CONFIG = textwrap.dedent(
    r"""
    [ac]
    tag = '@ac\({ticket}:(AC-\d{{2}})\)'
    run = "python3 tools/runner.py {files}"
    no_tests_exit_codes = [5]
    no_tests_patterns   = ["^collected 0 items"]

    [gates]
    light     = ["python3 tools/check.py {files}"]
    typecheck = [{ run = "python3 tools/typed.py", when = ["src/**/*.py"], cold = "--cold" }]

    [preflight]
    checks = ["true"]
    """
)

RUNNER = """import subprocess, sys
files = sys.argv[1:]
if not files:
    sys.exit(5)
sys.exit(max(subprocess.call([sys.executable, f]) for f in files))
"""
CHECK = """import sys
bad = [f for f in sys.argv[1:] if "BAD" in open(f).read()]
print("bad:", bad)
sys.exit(1 if bad else 0)
"""
TYPED = """import sys, pathlib
log = pathlib.Path(".harness/run/typed.log")
log.parent.mkdir(parents=True, exist_ok=True)
with log.open("a") as fh:
    fh.write(" ".join(sys.argv[1:]) + chr(10))
"""


class GitRepoCase(RepoCase):
    """A git repo on branch ``feature`` cut from ``main``, with toy gate tools."""

    config_text = CONFIG + GIT_CONFIG

    def setUp(self) -> None:
        super().setUp()
        import os
        import subprocess

        empty = self.write(".git-test-global", "")
        env = {"GIT_CONFIG_GLOBAL": str(empty), "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        saved = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        self.write(".gitignore", ".harness/run/\n.git-test-global\n")
        self.write("tools/runner.py", RUNNER)
        self.write("tools/check.py", CHECK)
        self.write("tools/typed.py", TYPED)
        self.write("src/app/__init__.py", "")
        for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "init"],
                     ["checkout", "-qb", "feature"]):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def git(self, *args):
        import subprocess

        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, check=True).stdout

    def commit_all(self, message="wip"):
        self.git("add", "-A")
        self.git("commit", "-qm", message)
