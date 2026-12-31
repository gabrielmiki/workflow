"""Shared helpers for the install-stamp tests (WF-179): a scratch harness source, a target, the CLI.

The source is a copy of this checkout's working-tree ``install.py``, ``ci/`` and ``template/``
(without ``__pycache__``/``*.pyc``), so a break applied to the working tree reaches it. Every git
call and every install runs hermetically: no system or global config, a fixed identity, and
``GIT_CEILING_DIRECTORIES`` at the temp root so no outer repository is found by accident.
"""

import math
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAMP = ".harness/install-stamp.toml"
HEADER = "# Written by install.py; do not edit."
SENTINEL = ("# Written by install.py; do not edit. Names the harness source of the last install or upgrade.\n"
            'mode      = "install"\nbranch    = "old"\ncommit    = "0000000000000000000000000000000000000000"\n'
            'dirty     = false\ninstalled = "2000-01-01T00:00:00Z"\n')
HOOK = "template/.claude/hooks/pretooluse.py"


def _ignore(_dir, names):
    return [n for n in names if n == "__pycache__" or n.endswith(".pyc")]


class StampCase(unittest.TestCase):
    """A temp root with a hermetic git env; helpers to build sources and targets and run the CLI."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        empty = self.tmp / "gitconfig"
        empty.write_text("")
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(empty),
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
                    "GIT_CEILING_DIRECTORIES": str(self.tmp), "PYTHONDONTWRITEBYTECODE": "1"})
        self.env = env

    def git(self, repo: Path, *args, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=check,
                              env=self.env)

    def commit(self, repo: Path, message: str = "c") -> str:
        """Commit everything in ``repo``; its new HEAD."""
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "--allow-empty", "-m", message)
        return self.git(repo, "rev-parse", "HEAD").stdout.strip()

    def make_source(self, where: Path | None = None, git: bool = True) -> Path:
        """A harness source at ``where`` (default ``<tmp>/source``); with ``git``, on ``main``, committed."""
        src = where or self.tmp / "source"
        src.mkdir(parents=True)
        shutil.copy2(ROOT / "install.py", src / "install.py")
        for name in ("ci", "template"):
            shutil.copytree(ROOT / name, src / name, ignore=_ignore)
        if git:
            self.git(src, "init", "-q", "-b", "main")
            self.commit(src, "source")
        return src

    def make_target(self, name: str = "target") -> Path:
        target = self.tmp / name
        target.mkdir()
        self.git(target, "init", "-q", "-b", "trunk")
        return target

    def run_install(self, src: Path, target: Path, *args: str) -> tuple[int, str]:
        """``python3 <src>/install.py <target> --ci none <args>``: exit code, stdout + stderr."""
        res = subprocess.run([sys.executable, str(src / "install.py"), str(target), "--ci", "none", *args],
                             capture_output=True, text=True, check=False, env=self.env)
        return res.returncode, res.stdout + res.stderr

    def timed_install(self, src: Path, target: Path, *args: str) -> tuple[int, str, int, int]:
        """``run_install`` plus the window ``[floor(start), ceil(end)]`` in epoch seconds."""
        start = datetime.now(timezone.utc).timestamp()
        code, out = self.run_install(src, target, *args)
        end = datetime.now(timezone.utc).timestamp()
        return code, out, math.floor(start), math.ceil(end)

    def stamp_path(self, target: Path) -> Path:
        return target / STAMP

    def read_stamp(self, target: Path, out: str = "") -> dict:
        """The parsed stamp; fails the test (an assertion) when there is none."""
        path = self.stamp_path(target)
        self.assertTrue(path.is_file(), f"no {STAMP} in the target\n{out[-3000:]}")
        return tomllib.loads(path.read_text())

    def assertInstalledIn(self, value, low: int, high: int):
        self.assertIsInstance(value, str)
        self.assertRegex(value, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        at = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        self.assertTrue(low <= at <= high, f"installed {value} not in [{low}, {high}]")

    def write_sentinel(self, target: Path) -> bytes:
        """Replace the stamp by ``SENTINEL`` and commit it; its bytes."""
        self.stamp_path(target).write_text(SENTINEL)
        self.commit(target, "sentinel")
        return self.stamp_path(target).read_bytes()

    def change_hook(self, src: Path) -> None:
        """A harness-owned file of the source gains a comment line (an upgrade would replace it)."""
        path = src / HOOK
        path.write_text(path.read_text() + "# changed by a WF-179 test\n")
