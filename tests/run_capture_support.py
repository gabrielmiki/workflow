"""Shared by the WF-163, WF-170 and WF-168 tests (tools/run_capture.py): made-up transcripts, a scratch project in a git repo.

Not a test module (``unittest discover`` collects only ``test*.py``). The script is run as a subprocess, so the
tests see only what a user sees: the exit code, stderr and the record folder. Names and paths here are made up:
``alice`` is the owner of the made-up home ``/Users/alice``, found nowhere in the real machine's paths.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "run_capture.py"
SKILL = "project-vision"
# Earlier than every fixture timestamp (2026-03-04T23:30:00Z): a fixture dated here was not "changed after the run".
BEFORE = "2026-03-01T00:00:00Z"
BEFORE_EPOCH = datetime(2026, 3, 1, tzinfo=timezone.utc).timestamp()
T_EPOCH = datetime(2026, 3, 4, 23, 30, tzinfo=timezone.utc).timestamp()  # the default timestamp of ``command``

# What would send git to another repository (a git hook or `git -c` sets some of these), or change what it reports.
ELSEWHERE = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
             "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX", "GIT_REPLACE_REF_BASE", "GIT_GRAFT_FILE", "GIT_SHALLOW_FILE",
             "GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE", "GIT_CONFIG", "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS")


def command(name: str, sid: str = "s-1", ts: str = "2026-03-04T23:30:00Z") -> dict:
    body = f"<command-name>/{name}</command-name>\n<command-message>{name}</command-message>\n<command-args></command-args>"
    return {"type": "user", "sessionId": sid, "timestamp": ts, "message": {"role": "user", "content": body}}


def said(text: str, sid: str = "s-1", ts: str = "2026-03-04T23:31:00Z") -> dict:
    return {"type": "user", "sessionId": sid, "timestamp": ts, "message": {"role": "user", "content": text}}


def tool_result(text: str, sid: str = "s-1") -> dict:
    block = {"type": "tool_result", "tool_use_id": "t1", "content": text}
    return {"type": "user", "sessionId": sid, "timestamp": "2026-03-04T23:32:00Z",
            "message": {"role": "user", "content": [block]}}


def assistant(usage: dict | None = None, writes: tuple = (), sid: str = "s-1") -> dict:
    blocks = [{"type": "tool_use", "id": "w", "name": "Write", "input": {"file_path": p, "content": "x"}} for p in writes]
    blocks.append({"type": "text", "text": "ok"})
    message = {"role": "assistant", "content": blocks}
    if usage is not None:
        message["usage"] = usage
    return {"type": "assistant", "sessionId": sid, "timestamp": "2026-03-04T23:33:00Z", "message": message}


def git(cwd, *args, env=None) -> str:
    out = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True)
    assert out.returncode == 0, f"git {' '.join(args)}: {out.stderr}"
    return out.stdout.strip()


def set_back(path: Path, when: float = BEFORE_EPOCH) -> None:
    """``path`` and every file and folder under it modified at ``when`` (as ``cp -p`` leaves a copy)."""
    for item in [path, *path.rglob("*")]:
        os.utime(item, (when, when), follow_symlinks=False)


def skill_folder(project: Path, name: str = SKILL) -> Path:
    """``project/.claude/skills/<name>/`` with two made-up files."""
    folder = project / ".claude" / "skills" / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("# made-up skill\n")
    (folder / "notes.md").write_text("more\n")
    return folder


class Case(unittest.TestCase):
    """A scratch folder with a project holding ``.claude/skills/project-vision/``, a runs dir that does not exist
    yet, and an environment in which git ignores the user's own configuration and stops above the scratch folder.

    The project is a git repository whose one commit, and its skill's files and folders, are dated ``BEFORE``."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wf163-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project = self.tmp / "work" / "pdemo"
        self.skill_dir = skill_folder(self.project)
        self.runs = self.tmp / "runs"
        empty = self.tmp / "gitconfig"
        empty.write_text("")
        kept = {k: v for k, v in os.environ.items()
                if k not in ELSEWHERE and not k.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))}
        self.env = {**kept, "GIT_CONFIG_GLOBAL": str(empty), "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CEILING_DIRECTORIES": str(self.tmp), "HOME": str(self.tmp / "home-elsewhere"),
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        self.first_commit = self.init_repo(self.project)
        set_back(self.skill_dir)

    def transcript(self, lines: list, name: str = "t.jsonl") -> Path:
        path = self.tmp / name
        path.write_text("".join(json.dumps(line) + "\n" if isinstance(line, dict) else line + "\n" for line in lines))
        return path

    def capture(self, transcript, *extra, tz: str | None = None, runs: Path | None = None, project: Path | None = None,
                cwd: Path | None = None):
        env = dict(self.env)
        if tz:
            env["TZ"] = tz
        argv = [sys.executable, str(SCRIPT), str(transcript), "--project", str(project or self.project),
                "--runs-dir", str(runs or self.runs), *extra]
        return subprocess.run(argv, env=env, capture_output=True, text=True, cwd=cwd)

    def capture_ok(self, transcript, *extra, runs: Path | None = None, **kw) -> Path:
        """Run it, require exit 0 and exactly one record folder; return that folder."""
        done = self.capture(transcript, *extra, runs=runs, **kw)
        self.assertEqual(done.returncode, 0, done.stderr)
        return self.only_record(runs)

    def folders(self, runs: Path | None = None) -> list[Path]:
        runs = runs or self.runs
        return sorted(p for p in runs.iterdir() if p.is_dir()) if runs.is_dir() else []

    def only_record(self, runs: Path | None = None) -> Path:
        found = self.folders(runs)
        self.assertEqual(len(found), 1, f"records: {[p.name for p in found]}")
        return found[0]

    def meta(self, folder: Path) -> dict:
        return json.loads((folder / "meta.json").read_text())

    def run_md(self, folder: Path) -> str:
        return (folder / "run.md").read_text()

    def init_repo(self, path: Path, branch: str = "main", date: str = BEFORE) -> str:
        """A repository at ``path`` with everything committed at ``date``; returns its HEAD."""
        git(path, "init", "-q", "-b", branch, env=self.env)
        return self.commit_all(path, "first", date)

    def commit_all(self, path: Path, message: str, date: str = BEFORE) -> str:
        """Commit everything under ``path``, authored and committed at ``date``; returns the new HEAD."""
        dated = {**self.env, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
        git(path, "add", "-A", env=dated)
        git(path, "commit", "-q", "-m", message, env=dated)
        return git(path, "rev-parse", "HEAD", env=self.env)

    def repo_at(self, path: Path) -> Path:
        """A second repository at ``path`` holding the skill folder, committed and set back like the project's."""
        path.mkdir(parents=True)
        folder = skill_folder(path)
        self.init_repo(path)
        set_back(folder)
        return path

    def head(self, path: Path) -> str:
        return git(path, "rev-parse", "HEAD", env=self.env)


def tree(path: Path) -> dict[str, bytes | str | None]:
    """Every entry under ``path`` by relative path: a file as its bytes, a folder as None, a symlink as its link text
    (never followed, so a link out of ``path`` shows as the link and not as what it points to)."""
    found = {}
    for root, dirs, files in os.walk(path):
        for name in dirs + files:
            item = Path(root, name)
            rel = item.relative_to(path).as_posix()
            found[rel] = f"-> {os.readlink(item)}" if item.is_symlink() else None if item.is_dir() else item.read_bytes()
    return found


def expected_skill_hash(skill_dir: Path) -> str:
    """sha256 over the files sorted by relative path, each as ``path NUL bytes NUL``."""
    digest = hashlib.sha256()
    for f in sorted(p for p in skill_dir.rglob("*") if p.is_file()):
        digest.update(f.relative_to(skill_dir).as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    return digest.hexdigest()
