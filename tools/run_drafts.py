#!/usr/bin/env python3
"""Turn the author's test ideas from run records into draft eval cases (WF-166, FR-EXP-04).

    python3 tools/run_drafts.py list --skill <name> [--runs-dir private/runs]
    python3 tools/run_drafts.py make --skill <name> --run <run> --item FB-NN --evals-dir <dir> [--runs-dir private/runs]

A run record is a folder under ``--runs-dir`` holding ``meta.json`` and ``run.md`` (written by
``tools/run_capture.py``, see ``render_run``) and, once the author gave feedback, ``feedback.md`` (written by
``tools/run_feedback.py``, see its "Item format"). Only items tagged ``test-idea`` are read. The run's skill is the
``skill`` field of its ``meta.json``, never its folder name. ``used.json`` in a run folder maps each item already
drafted to its case folder. Every refusal exits 2 with one line on stderr. Stdlib only.

``make`` writes the case folder ``<evals-dir>/<run>-<FB-NN>``: ``case.yaml`` (``status: draft``, the skill, the source
run and item), ``prompt.md`` (the author's messages from ``run.md``), ``graders/01-from-feedback.md`` (the item's text)
and an empty ``files/``. A draft is run-record content (NFR-EXP-01): its evals dir belongs under ``private/``, like the
runs dir. The script does not check where it writes; moving a reviewed case into a committed tree is the author's
step in /skill-eval, where they redact it.
"""

import argparse
import fcntl
import json
import os
import re
import shutil
import sys
from pathlib import Path

HEADER = re.compile(r"## (FB-\d{2,}) · (\S+) · \d{4}-\d{2}-\d{2}")
FENCE = re.compile(r"`{3,}")
USED_TMP = ".used.json.tmp"
ITEM_ID = re.compile(r"FB-\d{2,}")


class Refused(Exception):
    """A request that cannot be met; the message is the stderr line."""


def read_items(data: bytes) -> list:
    """The items of a ``feedback.md``, in file order, as ``(id, tag, text)``. A header-shaped line inside a fence is
    text, not an item."""
    lines = data.decode("utf-8", "surrogateescape").split("\n")
    found, i = [], 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if FENCE.fullmatch(line):  # a fence outside an item: skip to its end
            while i < len(lines) and lines[i] != line:
                i += 1
            i += 1
            continue
        m = HEADER.fullmatch(line)
        if not m:
            continue
        while i < len(lines) and lines[i].startswith("!["):
            i += 1
        if i + 1 >= len(lines) or lines[i] != "" or not FENCE.fullmatch(lines[i + 1]):
            continue
        fence, i = lines[i + 1], i + 2
        body = []
        while i < len(lines) and lines[i] != fence:
            body.append(lines[i])
            i += 1
        i += 1
        found.append((m.group(1), m.group(2), "\n".join(body)))
    return found


def read_meta(folder: Path) -> dict | None:
    try:
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) else None


def skill_runs(runs_dir: Path, skill: str) -> list:
    """The run folders whose ``meta.json`` names ``skill``, sorted by name."""
    if not runs_dir.is_dir():
        raise Refused(f"no runs dir {runs_dir}")
    return [folder for folder in sorted(runs_dir.iterdir())
            if folder.is_dir() and (read_meta(folder) or {}).get("skill") == skill]


def load_used(folder: Path) -> dict:
    """``used.json`` of a run: item id → case folder name. Absent is empty; anything but a JSON object is refused."""
    path = folder / "used.json"
    if not path.exists():
        return {}
    try:
        used = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Refused(f"{path} is not readable JSON: {e}") from None
    if not isinstance(used, dict):
        raise Refused(f"{path} is not a JSON object")
    return used


def feedback_items(folder: Path) -> list:
    path = folder / "feedback.md"
    return read_items(path.read_bytes()) if path.is_file() else []


def number(item_id: str) -> int:
    return int(item_id[3:])


def list_unused(runs_dir: Path, skill: str) -> list:
    """``(run, id, first line of the text)`` for each unused ``test-idea`` item of the skill's runs."""
    rows = []
    for folder in skill_runs(runs_dir, skill):
        used = load_used(folder)
        items = []
        for item_id, tag, text in feedback_items(folder):
            if tag == "test-idea" and item_id not in used:
                items.append((folder.name, item_id, text.split("\n", 1)[0]))
        rows += sorted(items, key=lambda row: number(row[1]))
    return rows


def author_messages(run_md: str) -> list:
    """The author's messages of a ``run.md``: its fenced blocks before the first ``## Files written`` outside a fence."""
    lines = run_md.split("\n")
    found, i = [], 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if line == "## Files written":
            break
        if FENCE.fullmatch(line):
            body = []
            while i < len(lines) and lines[i] != line:
                body.append(lines[i])
                i += 1
            i += 1
            found.append("\n".join(body))
    return found


def case_yaml(skill: str, run: str, item_id: str) -> str:
    # A JSON string is a YAML double-quoted scalar
    return (f"status: draft\nskill: {json.dumps(skill)}\nsource_run: {json.dumps(run)}\n"
            f"source_item: {json.dumps(item_id)}\n")


def write_case(case: Path, skill: str, run: str, item_id: str, messages: list, text: str) -> None:
    (case / "case.yaml").write_text(case_yaml(skill, run, item_id), encoding="utf-8")
    (case / "prompt.md").write_bytes(("\n\n".join(messages) + "\n").encode("utf-8", "surrogateescape"))
    (case / "graders").mkdir()
    (case / "graders" / "01-from-feedback.md").write_bytes(text.encode("utf-8", "surrogateescape") + b"\n")
    (case / "files").mkdir()


def write_used_bytes(folder: Path, data: bytes) -> None:
    """Replace ``used.json`` whole: a temp file with a fixed name, then a rename."""
    tmp = folder / USED_TMP
    with open(tmp, "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, folder / "used.json")


def write_used(folder: Path, used: dict) -> None:
    write_used_bytes(folder, (json.dumps(used, indent=2, sort_keys=True) + "\n").encode())


def make_case(runs_dir: Path, skill: str, run: str, item_id: str, evals_dir: Path) -> Path:
    """Write the draft case of one item and return its folder. Every check runs before the first write, under an
    exclusive ``flock`` on the run folder (as run_feedback.py takes it). Then the case folder is claimed by an exclusive
    ``mkdir``, the item is marked in ``used.json``, and the files are written; a failed write removes the folder and
    puts ``used.json`` back."""
    if not ITEM_ID.fullmatch(item_id):
        raise Refused(f"--item {item_id}: not an item id (FB-NN)")
    if run in ("", ".", "..") or "/" in run or os.sep in run or "\0" in run:
        raise Refused(f"--run {run}: not one folder name under --runs-dir")
    folder = runs_dir / run
    meta = read_meta(folder)
    if meta is None:
        raise Refused(f"--run {run}: no run record with a readable meta.json in {runs_dir}")
    if meta.get("skill") != skill:
        raise Refused(f"--run {run}: its skill {meta.get('skill')} is not {skill}")
    if not evals_dir.is_dir():
        raise Refused(f"no evals dir {evals_dir}")
    fd = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        (folder / USED_TMP).unlink(missing_ok=True)  # left by a make that crashed between its write and its rename
        used = load_used(folder)
        if item_id in used:
            raise Refused(f"{item_id} of {run}: already used, drafted as {used[item_id]}")
        items = {found: (tag, text) for found, tag, text in feedback_items(folder)}
        if item_id not in items:
            raise Refused(f"{item_id}: not found in {run}")
        tag, text = items[item_id]
        if tag != "test-idea":
            raise Refused(f"{item_id} of {run}: its tag {tag} is not test-idea")
        messages = author_messages((folder / "run.md").read_bytes().decode("utf-8", "surrogateescape"))
        case = evals_dir / f"{run}-{item_id}"
        try:
            os.mkdir(case)
        except FileExistsError:
            raise Refused(f"{case}: already exists") from None
        used_path = folder / "used.json"
        old = used_path.read_bytes() if used_path.exists() else None
        try:
            write_used(folder, {**used, item_id: case.name})
            write_case(case, skill, run, item_id, messages, text)
        except BaseException:
            shutil.rmtree(case, ignore_errors=True)
            if old is None:
                used_path.unlink(missing_ok=True)
            else:
                write_used_bytes(folder, old)
            raise
    finally:
        os.close(fd)
    return case


def parse(argv: list) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="run_drafts.py", description="Draft eval cases from test-idea feedback.")
    sub = parser.add_subparsers(dest="command", required=True)
    listing = sub.add_parser("list", help="print the unused test ideas of a skill's runs")
    listing.add_argument("--skill", required=True)
    listing.add_argument("--runs-dir", default="private/runs")
    make = sub.add_parser("make", help="write the draft eval case of one test-idea item")
    make.add_argument("--skill", required=True)
    make.add_argument("--run", required=True, help="the run record's folder name under --runs-dir")
    make.add_argument("--item", required=True, help="the item id, FB-NN")
    make.add_argument("--evals-dir", required=True,
                      help="an existing folder for the case; a draft is run-record content (NFR-EXP-01), so keep it "
                           "under private/ (moving a reviewed case into a committed tree is the redacting step of "
                           "/skill-eval)")
    make.add_argument("--runs-dir", default="private/runs")
    return parser.parse_args(argv)


def main(argv: list | None = None) -> int:
    args = parse(sys.argv[1:] if argv is None else argv)
    try:
        if args.command == "make":
            print(make_case(Path(args.runs_dir), args.skill, args.run, args.item, Path(args.evals_dir)))
            return 0
        rows = list_unused(Path(args.runs_dir), args.skill)
    except (Refused, OSError) as e:
        print(f"run_drafts: {e}", file=sys.stderr)
        return 2
    for row in rows:
        print("\t".join(row))
    return 0


if __name__ == "__main__":
    sys.exit(main())
