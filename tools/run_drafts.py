#!/usr/bin/env python3
"""Turn the author's test ideas from run records into draft eval cases (WF-166, FR-EXP-04).

    python3 tools/run_drafts.py list --skill <name> [--runs-dir private/runs]

A run record is a folder under ``--runs-dir`` holding ``meta.json`` and ``run.md`` (written by
``tools/run_capture.py``, see ``render_run``) and, once the author gave feedback, ``feedback.md`` (written by
``tools/run_feedback.py``, see its "Item format"). Only items tagged ``test-idea`` are read. The run's skill is the
``skill`` field of its ``meta.json``, never its folder name. ``used.json`` in a run folder maps each item already
drafted to its case folder. Every refusal exits 2 with one line on stderr. Stdlib only.
"""

import argparse
import json
import re
import sys
from pathlib import Path

HEADER = re.compile(r"## (FB-\d{2,}) · (\S+) · \d{4}-\d{2}-\d{2}")
FENCE = re.compile(r"`{3,}")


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


def parse(argv: list) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="run_drafts.py", description="Draft eval cases from test-idea feedback.")
    sub = parser.add_subparsers(dest="command", required=True)
    listing = sub.add_parser("list", help="print the unused test ideas of a skill's runs")
    listing.add_argument("--skill", required=True)
    listing.add_argument("--runs-dir", default="private/runs")
    return parser.parse_args(argv)


def main(argv: list | None = None) -> int:
    args = parse(sys.argv[1:] if argv is None else argv)
    try:
        rows = list_unused(Path(args.runs_dir), args.skill)
    except (Refused, OSError) as e:
        print(f"run_drafts: {e}", file=sys.stderr)
        return 2
    for row in rows:
        print("\t".join(row))
    return 0


if __name__ == "__main__":
    sys.exit(main())
