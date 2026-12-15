"""Shared by the WF-124 tests: run the guard hook in a scratch repository and read what it recorded.

``<T>`` is a temp folder made apart from the repository root, and ``<h>`` = ``<T>/home/zq7user``: a username found
nowhere else. ``HomeCase.refuse(path, …)`` runs ``guard.main`` with the payload on stdin, ``HOME`` set, unset or empty
for that call only, and returns ``(exit code, stderr, the one new scope_block line as raw text, that line parsed)``."""

import contextlib
import io
import json
import os
import pwd
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "template" / ".harness" / "bin"
TESTS = ROOT / "template" / ".harness" / "tests"
for _p in (str(BIN), str(TESTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from commands.hooks import guard  # noqa: E402  imported before any HOME patch
from core.records import config, state  # noqa: E402
from support import CONFIG, REVIEW_SCHEMAS  # noqa: E402

USER = "zq7user"
UNSET = object()


def dashed(path: str) -> str:
    """Claude Code's folder name for ``path``: every character that is not an ASCII letter or digit made ``-``."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def passwd_home() -> str | None:
    try:
        home = pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        return None
    return home if home and home.rstrip("/") and os.path.isabs(home) else None


class HomeCase(unittest.TestCase):
    """A scratch repository, armed for T-1 with ``src/app/**``; ``self.h`` is the made-up home."""

    repo_under_home = False

    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="home-")).resolve()
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.h = str(self.t / "home" / USER)
        Path(self.h).mkdir(parents=True)
        if self.repo_under_home:
            self.root = Path(self.h) / "GitHub" / "repo"
            self.root.mkdir(parents=True)
        else:
            self.root = Path(tempfile.mkdtemp(prefix="repo-")).resolve()
            self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self._write(".harness/config.toml", CONFIG)
        for name in REVIEW_SCHEMAS:
            self._write(f".harness/review/{name}", (BIN.parent / "review" / name).read_text(encoding="utf-8"))
        self.cfg = config.load(self.root)
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])
        scratch = Path(tempfile.mkdtemp(prefix="scratch-base-")).resolve()
        self.addCleanup(shutil.rmtree, scratch, ignore_errors=True)
        saved = guard.SCRATCH_BASE
        guard.SCRATCH_BASE = scratch
        self.addCleanup(setattr, guard, "SCRATCH_BASE", saved)

    def _write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    @property
    def store(self) -> Path:
        return self.root / "work" / "signals" / "signals.jsonl"

    def _lines(self) -> list[str]:
        return self.store.read_text(encoding="utf-8").splitlines() if self.store.is_file() else []

    def set_amendments(self, n: int) -> None:
        path = self.cfg.state_dir / "T-1.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data.setdefault("counters", {})["amendments"] = n
        path.write_text(json.dumps(data), encoding="utf-8")

    def refuse(self, file_path: str, *, tool: str = "Write", home=None):
        """``home``: a string for ``HOME``, ``UNSET`` to remove it; default ``self.h``."""
        home = self.h if home is None else home
        before = self._lines()
        env = {k: v for k, v in os.environ.items() if k != "HOME"}
        if home is not UNSET:
            env["HOME"] = home
        payload = {"tool_name": tool, "tool_input": {"file_path": file_path}, "session_id": "other",
                   "cwd": str(self.root)}
        err = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stderr(err):
            code = guard.main(io.StringIO(json.dumps(payload)))
        new = [line for line in self._lines()[len(before):] if json.loads(line).get("type") == "scope_block"]
        self.assertEqual(len(new), 1, f"expected one new scope_block line, got {new}")
        return code, err.getvalue(), new[0], json.loads(new[0])

    def assert_recorded(self, file_path: str, expected: str, **kw):
        code, _, raw, line = self.refuse(file_path, **kw)
        self.assertEqual(code, 2)
        self.assertEqual(line["detail"]["path"], expected, raw)
        return raw, line
