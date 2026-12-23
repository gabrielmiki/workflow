#!/usr/bin/env python3
"""Turn one Claude Code session transcript into a run record (WF-163, FR-EXP-01).

    python3 tools/run_capture.py <transcript.jsonl> --project <dir> [--runs-dir private/runs] [--skill-owner <dir>]

The record folder is ``<runs-dir>/<YYYY-MM-DD>-<skill>-<project name>/``. The project must be in a Git repository: its
top level and a key that tells clones apart go in ``meta.json`` (WF-170). Stdlib only.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

COMMAND = re.compile(r"<command-name>/([^<\s]+)</command-name>")
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")  # one path segment: no separator, never ``..``
SAFE_ID = re.compile(r"[A-Za-z0-9_-]+")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")  # ASCII digits: `\d` also matches other scripts' digits
GIT_TIMEOUT = 30.0  # seconds a git call may take; a blocking filesystem monitor must not hold the capture forever
# A home directory, by pattern, so the result does not depend on the machine that runs it: ``/Users/<name>``,
# ``/home/<name>`` and ``C:\Users\<name>`` in any case, and ``/root``. A name may hold spaces, so the words up to the next
# separator are taken as the name (``see /Users/bob and src/x`` loses ``and src``: losing words is the safe side);
# with no separator after them, the name ends at the first space.
HOME = re.compile(r"""(?:/(?:users|home)/|[a-z]:\\{1,2}users\\{1,2})(?:[^/\\\n"'`<>]*[^/\\\s"'`<>](?=[/\\])|[^/\\\s]+)"""
                  r"""|/root(?![^/\\\s"'`<>])""", re.IGNORECASE)
# a home folder (POSIX or Windows): its basename, spaces too, is its owner's name
HOME_FOLDER = re.compile(r"(?:/(?:users|home)/[^/]+|[a-z]:\\users\\[^\\]+)$", re.IGNORECASE)
RECORD_FILES = ("meta.json", "run.md")


def read_transcript(path: Path) -> list[dict]:
    """The JSON objects of a transcript, one per line; a line that is not JSON is skipped."""
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict):
            lines.append(line)
    return lines


def part(value, key: str):
    """``value[key]`` when ``value`` is an object, else None: a line of an odd shape gives nothing, it does not stop the run."""
    return value.get(key) if isinstance(value, dict) else None


def command_names(lines: list[dict]) -> list[str]:
    """The slash commands the author typed, in order."""
    names = []
    for line in lines:
        content = part(line.get("message"), "content") if line.get("type") == "user" else None
        if isinstance(content, str):
            names += COMMAND.findall(content)
    return names


def skill_calls(lines: list[dict], project: Path) -> list[str]:
    """The typed commands that are skills of the project (each has a folder under ``.claude/skills/``), in order."""
    return [name for name in command_names(lines)
            if SAFE_NAME.fullmatch(name) and (project / ".claude" / "skills" / name).is_dir()]


def first_time(lines: list[dict]) -> tuple[str, datetime] | None:
    """The date (the first 10 characters) and the instant of the first timestamp that reads as an ISO 8601 date-time;
    one without a zone is UTC."""
    for line in lines:
        stamp = line.get("timestamp")
        if not (isinstance(stamp, str) and DATE.fullmatch(stamp[:10]) and len(stamp) > 10):  # a date alone has no time
            continue
        try:
            moment = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        return stamp[:10], moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    return None


def session_of(lines: list[dict]) -> str | None:
    """The session id of the first line that has a well-formed one."""
    for line in lines:
        if isinstance(line.get("sessionId"), str) and SAFE_ID.fullmatch(line["sessionId"]):
            return line["sessionId"]
    return None


def tokens(lines: list[dict]) -> tuple[int, int]:
    """Input and output tokens summed over the assistant lines; a missing field counts 0."""
    total_in = total_out = 0
    for line in lines:
        if line.get("type") != "assistant":
            continue
        usage = part(line.get("message"), "usage")
        total_in += part(usage, "input_tokens") or 0
        total_out += part(usage, "output_tokens") or 0
    return total_in, total_out


def author_messages(lines: list[dict]) -> list[str]:
    """What the author typed: user lines whose content is a string, minus command lines and local-command output."""
    found = []
    for line in lines:
        content = part(line.get("message"), "content") if line.get("type") == "user" else None
        if isinstance(content, str) and "<command-name>" not in content and not content.startswith("<local-command-"):
            found.append(content)
    return found


def written_paths(lines: list[dict], project: Path) -> list[str]:
    """The files the run wrote with the Write tool, first write first, once each; relative to the project if under it."""
    found = []
    for line in lines:
        blocks = part(line.get("message"), "content") if line.get("type") == "assistant" else None
        for block in blocks if isinstance(blocks, list) else []:
            if part(block, "type") == "tool_use" and part(block, "name") == "Write":
                path = Path(part(part(block, "input"), "file_path") or "")
                shown = path.relative_to(project).as_posix() if path.is_relative_to(project) else str(path)
                if shown not in found:
                    found.append(shown)
    return found


def fenced(text: str) -> str:
    """``text`` in a code fence long enough that nothing inside it closes the fence."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{text}\n{fence}"


def render_run(lines: list[dict], skill: str, project: Path) -> str:
    parts = [f"# /{skill}"]
    parts += [fenced(message) for message in author_messages(lines)]
    paths = written_paths(lines, project)
    if paths:
        parts.append("## Files written\n" + "\n".join(f"- {path}" for path in paths))
    return "\n\n".join(parts) + "\n"


def redact(text: str) -> str:
    """``text`` with each home directory (``HOME``) replaced by ``[PRIVATE]``. Nothing else is changed: what the author
    typed is copied as typed, so a secret pasted into a message stays in the record (WF-168 D1)."""
    return HOME.sub("[PRIVATE]", text)


def public_name(path: Path) -> str:
    """The basename of ``path``, or ``home`` when ``path`` is a home folder (its basename is its owner's name)."""
    return "home" if HOME_FOLDER.search(str(path)) else path.name


def git_out(cwd: Path, *args: str, timeout: float) -> str | None:
    """The output of a git command run in ``cwd``, or None when it fails (not a repository, no commit yet).

    ``subprocess.TimeoutExpired`` goes to the caller when git does not answer in ``timeout`` seconds."""
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return done.stdout.strip() if done.returncode == 0 else None


def git_root(path: Path, timeout: float) -> Path | None:
    """The canonical top level of the Git repository holding ``path``, or None when it is in none."""
    top = git_out(path, "rev-parse", "--show-toplevel", timeout=timeout) if path.is_dir() else None
    return Path(top).resolve() if top else None


def repository_key(root: Path) -> str:
    """``<basename, other characters as "-">-<16 hex of sha256 of the root>``: clones of one name get different keys."""
    return re.sub(r"[^A-Za-z0-9._-]", "-", public_name(root)) + "-" + hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:16]


def skill_hash(skill_dir: Path) -> str:
    """sha256 over the files of the skill folder sorted by relative path, each as ``path NUL bytes NUL``."""
    digest = hashlib.sha256()
    for file in sorted(p for p in skill_dir.rglob("*") if p.is_file()):
        digest.update(file.relative_to(skill_dir).as_posix().encode() + b"\0" + file.read_bytes() + b"\0")
    return digest.hexdigest()


def changed_after(project: Path, skill: str, moment: datetime, timeout: float) -> str | None:
    """What of the skill changed after ``moment``, or None: the first file or folder of the skill folder (the folder
    itself first, so an added or deleted file shows) modified later, as a path relative to the project; else the last
    commit touching the folder when it was committed later. Then the files read now are not the version that ran."""
    skill_dir = project / ".claude" / "skills" / skill
    limit = moment.timestamp()
    for item in [skill_dir, *sorted(skill_dir.rglob("*"))]:
        # a symlink counts its target's time too: the files read now are the target's
        if max(item.lstat().st_mtime, item.stat().st_mtime if item.exists() else 0) > limit:
            return item.relative_to(project).as_posix()
    last = git_out(project, "log", "-1", "--format=%H %ct", "--", str(skill_dir), timeout=timeout)
    if last:
        commit, seconds = last.split()
        if int(seconds) > limit:
            return f"commit {commit}"
    return None


def skill_stamp(project: Path, skill: str, timeout: float) -> dict:
    """Which version of the skill ran: the project's HEAD, whether the skill's files differ from it, and their hash."""
    skill_dir = project / ".claude" / "skills" / skill
    commit = git_out(project, "rev-parse", "HEAD", timeout=timeout)
    changes = None if commit is None else git_out(project, "status", "--porcelain", "--", str(skill_dir), timeout=timeout)
    return {"commit": commit, "dirty": None if changes is None else bool(changes), "skill_hash": skill_hash(skill_dir)}


def variant_stamp(variant_from: Path | None, timeout: float) -> dict:
    """The branch and commit of the workflow checkout the skills were installed from; both None without one."""
    if variant_from is None:
        return {"variant_branch": None, "variant_commit": None}
    return {"variant_branch": git_out(variant_from, "branch", "--show-current", timeout=timeout) or None,
            "variant_commit": git_out(variant_from, "rev-parse", "HEAD", timeout=timeout)}


def already_captured(runs_dir: Path, session_id: str) -> str | None:
    """The name of the record folder under ``runs_dir`` that holds this session, or None. Every folder is read, so a
    capture under another folder name (another ``--project``) is found too; an unreadable meta.json is passed over."""
    for meta in sorted(runs_dir.glob("*/meta.json")):
        try:
            if json.loads(meta.read_text(encoding="utf-8")).get("session_id") == session_id:
                return meta.parent.name
        except (OSError, ValueError, AttributeError):
            continue
    return None


def record_folder(runs_dir: Path, base: str, session_id: str) -> Path:
    """The folder of this session: the first of ``base``, ``base-<session id start>`` and ``base-<session id>`` that is
    free or already this session's. The last one is unique to the session, so no other session's record is overwritten."""
    candidates = (base, f"{base}-{session_id[:8]}", f"{base}-{session_id}")
    for name in candidates:
        meta = runs_dir / name / "meta.json"
        if not meta.is_file() or json.loads(meta.read_text(encoding="utf-8")).get("session_id") == session_id:
            return runs_dir / name
    return runs_dir / candidates[-1]


def identity(lines: list[dict], project: Path) -> tuple[str, str, str, datetime]:
    """The skill, session id, date and start instant of the run; ValueError says what the transcript lacks, or that it
    calls more than one skill (one record is one execution of one skill).

    Each becomes a part of a folder name, so each is checked here: none can hold a separator.
    """
    calls = skill_calls(lines, project)
    if len(calls) > 1:
        raise ValueError(f"calls more than one skill: {', '.join(calls)}")
    skill, session_id, start = calls[0] if calls else None, session_of(lines), first_time(lines)
    for value, what in ((skill, "a call of a skill of the project"), (session_id, "a session id"), (start, "a dated line")):
        if value is None:
            raise ValueError(f"has no {what}")
    return skill, session_id, *start


def write_record(lines: list[dict], project: Path, runs_dir: Path, variant_from: Path | None = None,
                 git_timeout: float = GIT_TIMEOUT, skill_owner: Path | None = None) -> Path:
    """Write the record of the run; ValueError says why it is refused, and then nothing is written."""
    skill, session_id, date, moment = identity(lines, project)
    root = git_root(project, git_timeout)
    if root is None:
        raise ValueError("the project is not in a Git repository")
    owner = None if skill_owner is None else git_root(skill_owner, git_timeout)
    if skill_owner is not None and owner is None:
        raise ValueError("the --skill-owner folder is not in a Git repository")
    captured = already_captured(runs_dir, session_id)
    if captured is not None:
        raise ValueError(f"session {session_id} is already captured in {captured}: a run is captured once")
    changed = changed_after(project, skill, moment, git_timeout)
    if changed is not None:
        raise ValueError(f"{changed} changed after the run: capture a run before editing its skill")
    input_tokens, output_tokens = tokens(lines)
    meta = {"session_id": session_id, "skill": skill, "project": public_name(project), "date": date,
            "repository_root": None, "repository_key": repository_key(root), "skill_owner_root": None,
            "input_tokens": input_tokens, "output_tokens": output_tokens, **skill_stamp(project, skill, git_timeout),
            **variant_stamp(variant_from, git_timeout)}
    # The two roots are the record's identity and stay verbatim, in meta.json only; every other field is redacted.
    meta = {key: redact(value) if isinstance(value, str) else value for key, value in meta.items()}
    meta["repository_root"], meta["skill_owner_root"] = str(root), None if owner is None else str(owner)
    folder = record_folder(runs_dir, f"{date}-{skill}-{public_name(project)}", session_id)
    # a symlink in its place would send the record elsewhere: write only into a folder directly under the runs dir
    if folder.resolve().parent != runs_dir.resolve() or folder.resolve().name != folder.name:
        raise ValueError(f"{folder.name} in the runs dir is not a folder of its own: remove it or pick another --runs-dir")
    # and a symlink in place of one of its files would send that file elsewhere: checked before anything is written
    for name in RECORD_FILES:
        if (folder / name).is_symlink():
            raise ValueError(f"{folder.name}/{name} in the runs dir is a symlink: remove it or pick another --runs-dir")
    folder.mkdir(parents=True, exist_ok=True)
    # meta.json last: it marks the session captured, so a write that fails before it leaves the run capturable
    write_file(folder / "run.md", redact(render_run(lines, skill, project)))
    write_file(folder / "meta.json", json.dumps(meta, indent=2) + "\n")
    return folder


def write_file(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` without following a symlink there or in place of its folder (one planted after the
    check is refused, not used): the file is opened relative to its folder, itself opened without following."""
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    folder = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | nofollow)
    try:
        fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | nofollow, 0o644, dir_fd=folder)
    finally:
        os.close(folder)
    with open(fd, "w", encoding="utf-8") as file:
        file.write(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("transcript", type=Path)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--runs-dir", type=Path, default=Path("private/runs"))
    parser.add_argument("--skill-owner", type=Path, help="the repository that owns the skill: its top level goes in meta.json")
    parser.add_argument("--variant-from", type=Path, help="a workflow checkout: its branch and commit go in meta.json")
    parser.add_argument("--git-timeout", type=float, default=GIT_TIMEOUT, help="seconds a git call may take (default 30)")
    args = parser.parse_args(argv)
    try:
        lines = read_transcript(args.transcript)
    except (OSError, ValueError) as error:
        print(f"run_capture: cannot read {args.transcript}: {type(error).__name__}", file=sys.stderr)
        return 2
    project = args.project.resolve()
    try:
        folder = write_record(lines, project, args.runs_dir, args.variant_from, args.git_timeout, args.skill_owner)
    except ValueError as error:
        print(f"run_capture: {args.transcript} {error}", file=sys.stderr)
        return 2
    except OSError as error:  # a symlink planted after the check, a full disk: the error's text may name a home path
        print(f"run_capture: {args.transcript} cannot write the record: {type(error).__name__}", file=sys.stderr)
        return 2
    except subprocess.TimeoutExpired as error:
        print(f"run_capture: {args.transcript}: git did not answer in {error.timeout:g} s", file=sys.stderr)
        return 2
    print(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
