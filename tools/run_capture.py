#!/usr/bin/env python3
"""Turn one Claude Code session transcript into a run record (WF-163, FR-EXP-01).

    python3 tools/run_capture.py <transcript.jsonl> --project <dir> [--runs-dir private/runs]

The record folder is ``<runs-dir>/<YYYY-MM-DD>-<skill>-<project name>/``. Stdlib only.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

COMMAND = re.compile(r"<command-name>/([^<\s]+)</command-name>")
HOME = re.compile(r"/(?:Users|home)/[^/\s]+")  # by pattern, so the result does not depend on the machine that runs it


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


def command_names(lines: list[dict]) -> list[str]:
    """The slash commands the author typed, in order."""
    names = []
    for line in lines:
        content = line.get("message", {}).get("content") if line.get("type") == "user" else None
        if isinstance(content, str):
            names += COMMAND.findall(content)
    return names


def find_skill(lines: list[dict], project: Path) -> str | None:
    """The first command that is a skill of the project (it has a folder under ``.claude/skills/``)."""
    for name in command_names(lines):
        if (project / ".claude" / "skills" / name).is_dir():
            return name
    return None


def first_date(lines: list[dict]) -> str:
    """The UTC date (the first 10 characters) of the first timestamp in the transcript."""
    for line in lines:
        if isinstance(line.get("timestamp"), str):
            return line["timestamp"][:10]
    return ""


def tokens(lines: list[dict]) -> tuple[int, int]:
    """Input and output tokens summed over the assistant lines; a missing field counts 0."""
    total_in = total_out = 0
    for line in lines:
        if line.get("type") != "assistant":
            continue
        usage = line.get("message", {}).get("usage") or {}
        total_in += usage.get("input_tokens") or 0
        total_out += usage.get("output_tokens") or 0
    return total_in, total_out


def author_messages(lines: list[dict]) -> list[str]:
    """What the author typed: user lines whose content is a string, minus command lines and local-command output."""
    found = []
    for line in lines:
        content = line.get("message", {}).get("content") if line.get("type") == "user" else None
        if isinstance(content, str) and "<command-name>" not in content and not content.startswith("<local-command-"):
            found.append(content)
    return found


def written_paths(lines: list[dict], project: Path) -> list[str]:
    """The files the run wrote with the Write tool, first write first, once each; relative to the project if under it."""
    found = []
    for line in lines:
        blocks = line.get("message", {}).get("content") if line.get("type") == "assistant" else None
        for block in blocks if isinstance(blocks, list) else []:
            if block.get("type") == "tool_use" and block.get("name") == "Write":
                path = Path(block.get("input", {}).get("file_path", ""))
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
    """``text`` with each home directory (``/Users/<name>``, ``/home/<name>``) replaced by ``[PRIVATE]``."""
    return HOME.sub("[PRIVATE]", text)


def git_out(cwd: Path, *args: str) -> str | None:
    """The output of a git command run in ``cwd``, or None when it fails (not a repository, no commit yet)."""
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else None


def skill_hash(skill_dir: Path) -> str:
    """sha256 over the files of the skill folder sorted by relative path, each as ``path NUL bytes NUL``."""
    digest = hashlib.sha256()
    for file in sorted(p for p in skill_dir.rglob("*") if p.is_file()):
        digest.update(file.relative_to(skill_dir).as_posix().encode() + b"\0" + file.read_bytes() + b"\0")
    return digest.hexdigest()


def skill_stamp(project: Path, skill: str) -> dict:
    """Which version of the skill ran: the project's HEAD, whether the skill's files differ from it, and their hash."""
    skill_dir = project / ".claude" / "skills" / skill
    commit = git_out(project, "rev-parse", "HEAD")
    changes = None if commit is None else git_out(project, "status", "--porcelain", "--", str(skill_dir))
    return {"commit": commit, "dirty": None if changes is None else bool(changes), "skill_hash": skill_hash(skill_dir)}


def variant_stamp(variant_from: Path | None) -> dict:
    """The branch and commit of the workflow checkout the skills were installed from; both None without one."""
    if variant_from is None:
        return {"variant_branch": None, "variant_commit": None}
    return {"variant_branch": git_out(variant_from, "branch", "--show-current") or None,
            "variant_commit": git_out(variant_from, "rev-parse", "HEAD")}


def record_folder(runs_dir: Path, base: str, session_id: str) -> Path:
    """The folder of this session: ``base``, or ``base-<session id start>`` when ``base`` holds another session."""
    for name in (base, f"{base}-{session_id[:8]}"):
        meta = runs_dir / name / "meta.json"
        if not meta.is_file() or json.loads(meta.read_text(encoding="utf-8")).get("session_id") == session_id:
            return runs_dir / name
    return runs_dir / f"{base}-{session_id[:8]}"


def write_record(lines: list[dict], project: Path, runs_dir: Path, variant_from: Path | None = None) -> Path:
    skill = find_skill(lines, project)
    session_id = next((line["sessionId"] for line in lines if "sessionId" in line), "")
    date = first_date(lines)
    input_tokens, output_tokens = tokens(lines)
    meta = {"session_id": session_id, "skill": skill, "project": project.name, "date": date,
            "input_tokens": input_tokens, "output_tokens": output_tokens, **skill_stamp(project, skill),
            **variant_stamp(variant_from)}
    folder = record_folder(runs_dir, f"{date}-{skill}-{project.name}", session_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "meta.json").write_text(redact(json.dumps(meta, indent=2)) + "\n", encoding="utf-8")
    (folder / "run.md").write_text(redact(render_run(lines, skill, project)), encoding="utf-8")
    return folder


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("transcript", type=Path)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--runs-dir", type=Path, default=Path("private/runs"))
    parser.add_argument("--variant-from", type=Path, help="a workflow checkout: its branch and commit go in meta.json")
    args = parser.parse_args(argv)
    try:
        lines = read_transcript(args.transcript)
    except OSError as error:
        print(f"run_capture: cannot read {args.transcript}: {error.strerror}", file=sys.stderr)
        return 2
    project = args.project.resolve()
    if find_skill(lines, project) is None:
        print(f"run_capture: {args.transcript} has no call of a skill of the project", file=sys.stderr)
        return 2
    folder = write_record(lines, project, args.runs_dir, args.variant_from)
    print(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
