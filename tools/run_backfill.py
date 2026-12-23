#!/usr/bin/env python3
"""Import the feedback of runs made before run capture existed into run records (WF-167, issue #161).

    python3 tools/run_backfill.py notes <file> --project <name> [--runs-dir private/runs] [--img <file>]...
    python3 tools/run_backfill.py log <file> --project <name> [--runs-dir private/runs]

``notes`` takes one ``<skill>-run-notes.md``: its header (the lines before the first ``## ``) holds the session id and
the run's date; the body of its ``## 0. My feedback`` section becomes one ``note`` item, with the ``--img`` files that
still exist (a missing one is a warning), and the file is kept byte for byte as ``notes.md``. The record folder is ``<runs-dir>/<date>-<skill>-<project>/``, as ``tools/run_capture.py``
names it; the identity fields a backfill cannot know are null, never guessed.

``log`` takes a feedback log: each ``## <skill>, <what> (YYYY-MM-DD)`` section is one record (no session id, no
``notes.md``), each of its paragraphs one item, tagged by how it starts (``STARTS``). Text before the first heading is not imported.

Every item is written by ``tools/run_feedback.py`` itself, so there is one writer. Records are built in a staging
folder under ``--runs-dir`` and renamed into place at the end. Exit 0 prints one record folder per line; a refusal
exits 2 with ``run_backfill: <file>: <reason>`` and writes nothing. Stdlib only.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WRITER = Path(__file__).resolve().parent / "run_feedback.py"
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")  # one path segment, as in run_capture.py
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
NOTES_NAME = re.compile(r"(.+)-run-notes\.md")
SESSION = re.compile(r"Session id of the original run[^A-Za-z0-9_\n-]*([A-Za-z0-9_-]+)")
FEEDBACK_HEADING = "## 0. My feedback"
HEADING = re.compile(r"## (?P<skill>[^,]+), (?P<what>.*) \((?P<date>\d{4}-\d{2}-\d{2})\)")
# A paragraph's tag: the first prefix it starts with (case-sensitive), else ``note``.
STARTS = (("Liked:", "liked"), ("Found by the skill:", "liked"), ("Rough spots", "fault"), ("Faults seen", "fault"),
          ("Test ideas:", "test-idea"), ("Request", "request"))
# The run_capture.py keys a backfill cannot know; tests/run_backfill_support.py checks the set against write_record.
IDENTITY = ("repository_root", "repository_key", "skill_owner_root", "input_tokens", "output_tokens", "commit",
            "dirty", "skill_hash", "variant_branch", "variant_commit")


class Refused(Exception):
    """An import that cannot happen; the message is the reason on stderr."""


def sections(text: str) -> tuple:
    """The header lines (before the first ``## ``), then ``(heading line, body lines)`` per ``## `` heading; a CRLF
    line end counts as a line end."""
    header, found = [], []
    for line in re.split(r"\r?\n", text):
        if line.startswith("## "):
            found.append((line, []))
        elif found:
            found[-1][1].append(line)
        else:
            header.append(line)
    return header, found


def trimmed(lines: list) -> str:
    """The lines joined, blank lines at both ends removed."""
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return "\n".join(lines)


def tag_for(paragraph: str) -> str:
    return next((tag for prefix, tag in STARTS if paragraph.startswith(prefix)), "note")


def paragraphs(lines: list) -> list:
    """The blocks between blank lines, each joined verbatim."""
    found, block = [], []
    for line in lines + [""]:
        if line.strip():
            block.append(line)
        elif block:
            found.append("\n".join(block))
            block = []
    return found


def meta(session_id, skill: str, project: str, date: str, what, source: str) -> dict:
    return {"session_id": session_id, "skill": skill, "project": project, "date": date, **dict.fromkeys(IDENTITY),
            "what": what, "source": source}


def parse_notes(path: Path, text: str) -> dict:
    name = NOTES_NAME.fullmatch(path.name)
    if not name or not SAFE_NAME.fullmatch(name.group(1)):
        raise Refused("the file name is not <skill>-run-notes.md, with <skill> one safe name")
    header, found = sections(text)
    head = "\n".join(header)
    session = SESSION.search(head)
    date = DATE.search(head)
    feedback = next((trimmed(body) for heading, body in found if heading.startswith(FEEDBACK_HEADING)), "")
    return {"skill": name.group(1), "session": session and session.group(1), "date": date and date.group(0),
            "feedback": feedback}


def parse_log(text: str) -> list:
    """One ``(skill, what, date, paragraphs)`` per section."""
    records = []
    for heading, body in sections(text)[1]:
        shape = HEADING.fullmatch(heading)
        if not shape:
            raise Refused(f"a heading is not shaped `<skill>, <what> (YYYY-MM-DD)`: {heading}")
        if not SAFE_NAME.fullmatch(shape["skill"]):
            raise Refused(f"the skill is not one safe name: {heading}")
        records.append((shape["skill"], shape["what"], shape["date"], paragraphs(body)))
    return records


def warn(path: Path, message: str) -> None:
    print(f"run_backfill: {path}: {message}", file=sys.stderr)


def write_item(stage: Path, name: str, tag: str, text: str, images: list) -> None:
    """One item, by the writer; its refusal is this import's refusal."""
    argv = [sys.executable, str(WRITER), "--tag", tag, "--run", name, "--runs-dir", str(stage), "--json"]
    for image in images:
        argv += ["--img", image]
    done = subprocess.run([*argv, "--", text], capture_output=True)
    if done.returncode:
        raise Refused(done.stderr.decode(errors="replace").strip() or f"run_feedback.py exited {done.returncode}")


def unique_name(base: str, taken: set) -> str:
    """``base``, or ``base-2``, ``base-3``... when an earlier record of the same import took it."""
    name, n = base, 1
    while name in taken:
        n += 1
        name = f"{base}-{n}"
    return name


def check_project(project: str) -> None:
    if not SAFE_NAME.fullmatch(project):
        raise Refused(f"--project is not one safe name: {project}")


def check_free(runs_dir: Path, records: list) -> None:
    """Every target folder is free, before anything is written."""
    for record in records:
        if (runs_dir / record["name"]).exists():
            raise Refused(f"{record['name']} already holds a record in {runs_dir}")


def captured(runs_dir: Path, session: str):
    """The record under ``runs_dir`` that holds this session, if any: the rule of ``run_capture.already_captured``,
    which owns it (tests/test_run_backfill_ac05.py compares the two)."""
    for path in sorted(runs_dir.glob("*/meta.json")):
        try:
            if json.loads(path.read_text(encoding="utf-8")).get("session_id") == session:
                return path.parent
        except (OSError, ValueError, AttributeError):
            continue
    return None


def take_back(placed: list, stage: Path) -> str:
    """Move the records a refused import already placed back into its stage, last first, so the refusal writes
    nothing; empties ``placed`` and returns the stderr note on any it could not move."""
    left = []
    while placed:
        target = placed.pop()
        try:
            os.rename(target, stage / target.name)
        except OSError:
            left.append(target.name)
    return f" (left in place: {', '.join(left)})" if left else ""


def build(runs_dir: Path, records: list) -> list:
    """Write every record in a stage under ``runs_dir``, then rename each into place; returns the placed folders.
    A refusal takes back the records already placed (``take_back``), removes the stage, and removes every folder of
    ``runs_dir`` this call created. Only a crash between two renames leaves the earlier records."""
    created, missing = [], runs_dir
    while not missing.exists():
        created.append(missing)
        missing = missing.parent
    runs_dir.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".run_backfill-", dir=runs_dir))
    placed = []
    try:
        for record in records:
            folder = stage / record["name"]
            folder.mkdir()
            (folder / "meta.json").write_text(json.dumps(record["meta"], indent=2) + "\n", encoding="utf-8")
            if record.get("notes") is not None:
                (folder / "notes.md").write_bytes(record["notes"])
            for tag, text, images in record["items"]:
                if text.strip():  # the writer's own rule: no item for an empty text, and the record still stands
                    write_item(stage, record["name"], tag, text, images)
        try:
            for record in records:
                target = runs_dir / record["name"]
                # Another writer may have taken the name since check_free
                if target.exists():
                    raise Refused(f"{record['name']} was taken during the import")
                try:
                    os.rename(stage / record["name"], target)
                except OSError as error:
                    raise Refused(f"could not place {record['name']}: {error.strerror}") from None
                placed.append(target)
        except Refused as refused:
            raise Refused(f"{refused}{take_back(placed, stage)}") from None
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        for folder in created if not placed else ():
            try:
                folder.rmdir()  # deepest first, and only while empty: never what another writer put there meanwhile
            except OSError:
                break
    return placed


def import_notes(path: Path, project: str, runs_dir: Path, images: list = ()) -> Path:
    check_project(project)
    data = path.read_bytes()
    notes = parse_notes(path, data.decode("utf-8"))
    if notes["session"] is None:
        raise Refused("no `Session id of the original run` line in the header")
    if notes["date"] is None:
        raise Refused("no YYYY-MM-DD date in the header")
    if images and not notes["feedback"].strip():
        raise Refused("--img needs the feedback section, which is absent or empty")
    if (holder := captured(runs_dir, notes["session"])) is not None:
        raise Refused(f"session {notes['session']} is already in {holder.name}")
    record = {"name": f"{notes['date']}-{notes['skill']}-{project}", "notes": data,
              "meta": meta(notes["session"], notes["skill"], project, notes["date"], None, "notes")}
    check_free(runs_dir, [record])
    found = []
    for image in images:
        if not Path(image).is_file():
            # A screenshot of an old run may be gone: the record is still worth having
            warn(path, f"no image {image}, skipped")
            continue
        found.append(image)
    record["items"] = [("note", notes["feedback"], found)]
    return build(runs_dir, [record])[0]


def import_log(path: Path, project: str, runs_dir: Path) -> list:
    check_project(project)
    records = []
    for skill, what, date, texts in parse_log(path.read_bytes().decode("utf-8")):
        name = unique_name(f"{date}-{skill}-{project}", {record["name"] for record in records})
        records.append({"name": name, "meta": meta(None, skill, project, date, what, "log"),
                        "items": [(tag_for(text), text, []) for text in texts]})
    check_free(runs_dir, records)
    return build(runs_dir, records)


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    notes = commands.add_parser("notes", help="one <skill>-run-notes.md")
    notes.add_argument("file")
    notes.add_argument("--img", action="append", default=[], help="an image for the feedback item (repeatable)")
    log = commands.add_parser("log", help="a feedback log, one section per run")
    log.add_argument("file")
    for command in (notes, log):
        command.add_argument("--project", required=True)
        command.add_argument("--runs-dir", default="private/runs")
    args = parser.parse_args(argv)
    try:
        if args.command == "notes":
            placed = [import_notes(Path(args.file), args.project, Path(args.runs_dir), args.img)]
        else:
            placed = import_log(Path(args.file), args.project, Path(args.runs_dir))
    except (Refused, OSError, UnicodeDecodeError) as error:
        print(f"run_backfill: {args.file}: {error}", file=sys.stderr)
        return 2
    for folder in placed:
        print(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
