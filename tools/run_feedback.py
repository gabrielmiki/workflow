#!/usr/bin/env python3
"""Save one piece of feedback, the author's text byte for byte, into a run record (WF-165).

    python3 tools/run_feedback.py --tag <tag> --run <name> --runs-dir <dir> [--json] [--img <file>]... -- <text>

The run record is ``<runs-dir>/<name>``, a folder holding ``meta.json`` (written by ``tools/run_capture.py``). The
item is appended to its ``feedback.md`` and never rewritten; each image is checked for its structure (PNG, JPEG,
WebP) and copied to ``images/FB-NN-k.<ext>``. Everything after the first ``--`` is the text, exactly one argument.

Item format::

    ## FB-01 · note · 2026-12-23
    ![FB-01-1](images/FB-01-1.png)

    ```
    <text, byte for byte>
    ```

The date is the UTC date of the save. The fence is longer than any run of backticks in the text, so no text line is
ever read as an item. Every refusal exits 2 with nothing on stdout and nothing written. Savers of one run take turns
under an exclusive ``flock`` on the run folder, from reading the next id to the end of the append.
"""

import argparse
import datetime
import json
import os
import re
import sys
from pathlib import Path

TAGS = ("liked", "fault", "request", "test-idea", "note")
EXTS = (".png", ".jpg", ".jpeg", ".webp")
HEADER = re.compile(rb"^## FB-(\d+) \xc2\xb7 ")


class Refused(Exception):
    """A save that cannot happen; the message is the stderr line."""


def split_argv(argv: list) -> tuple:
    """Options before the first ``--``, the one text after it (argparse never sees the text)."""
    if "--" not in argv:
        raise Refused("the text goes after `--`: ... -- <text>")
    at = argv.index("--")
    rest = argv[at + 1:]
    if len(rest) != 1:
        raise Refused(f"exactly one text argument goes after `--`, got {len(rest)} (quote the text)")
    return argv[:at], rest[0]


def parse_options(opts: list) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="run_feedback.py", description="Save one feedback item into a run record.")
    parser.add_argument("--tag", required=True, choices=TAGS)
    parser.add_argument("--run", required=True, help="the run record's folder name under --runs-dir")
    parser.add_argument("--runs-dir", required=True)
    parser.add_argument("--json", action="store_true", help="print the receipt as one JSON object")
    parser.add_argument("--img", action="append", default=[], help="an image to attach (repeatable)")
    return parser.parse_args(opts)


def fenced(text: bytes) -> bytes:
    """A fence longer than the longest run of backticks in ``text`` (at least 3), as run_capture.py does."""
    longest = max((len(run) for run in re.findall(rb"`+", text)), default=0)
    return b"`" * max(3, longest + 1)


def next_id(data: bytes) -> str:
    """One more than the highest ``FB-NN`` header outside a fence."""
    highest, fence = 0, None
    for line in data.split(b"\n"):
        if fence is not None:
            if line == fence:
                fence = None
        elif re.fullmatch(rb"`{3,}", line):
            fence = line
        elif m := HEADER.match(line):
            highest = max(highest, int(m.group(1)))
    return f"FB-{highest + 1:02d}"


def item_bytes(item_id: str, tag: str, date: str, images: list, text: str) -> bytes:
    body = text.encode("utf-8", "surrogateescape")
    fence = fenced(body)
    head = f"## {item_id} · {tag} · {date}\n".encode()
    cites = b"".join(f"![{p.stem}](images/{p.name})\n".encode() for p in images)
    return head + cites + b"\n" + fence + b"\n" + body + b"\n" + fence + b"\n"


def validate(args: argparse.Namespace, text: str) -> tuple:
    """Every check that can refuse, before anything is written; returns the run folder and the image paths."""
    if not text.strip():
        raise Refused("the text is empty")
    run = args.run
    if run in ("", ".", "..") or "/" in run or os.sep in run or "\0" in run:
        raise Refused(f"--run is one folder name under --runs-dir, not a path: {run}")
    folder = Path(args.runs_dir).resolve() / run
    if not folder.is_dir():
        raise Refused(f"no run folder {run} in {args.runs_dir}")
    if not (folder / "meta.json").is_file():
        raise Refused(f"{run} is not a run record: it has no meta.json")
    images = []
    for name in args.img:
        path = Path(name)
        if not path.is_file():
            raise Refused(f"no image file {name}")
        if path.suffix.lower() not in EXTS:
            raise Refused(f"{path.name}: only PNG, JPEG and WebP images are taken ({', '.join(EXTS)})")
        images.append(path)
    return folder, images


def save(folder: Path, tag: str, text: str, sources: list) -> dict:
    fd = os.open(folder, os.O_RDONLY)
    try:
        feedback = folder / "feedback.md"
        old = feedback.read_bytes() if feedback.exists() else b""
        item_id = next_id(old)
        images = folder / "images"
        made_dir = bool(sources) and not images.exists()
        copied = []
        try:
            if made_dir:
                images.mkdir()
            for k, src in enumerate(sources, 1):
                dest = images / f"{item_id}-{k}{src.suffix.lower()}"
                try:
                    out = open(dest, "xb")
                except OSError as e:
                    raise Refused(f"could not copy {src.name} to images/{dest.name}: {e.strerror}") from None
                copied.append(dest)
                with out, open(src, "rb") as inp:
                    while block := inp.read(1 << 20):
                        out.write(block)
            lead = b"" if not old else b"\n" if old.endswith(b"\n") else b"\n\n"
            date = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
            with open(feedback, "ab") as out:
                out.write(lead + item_bytes(item_id, tag, date, copied, text))
                out.flush()
                os.fsync(out.fileno())
        except BaseException:
            for path in copied:
                path.unlink(missing_ok=True)
            if made_dir:
                try:
                    images.rmdir()
                except OSError:
                    pass
            raise
    finally:
        os.close(fd)
    return {"item_id": item_id, "tag": tag, "run_folder": str(folder), "images": [str(p) for p in copied]}


def main(argv: list | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        opts, text = split_argv(argv)
        args = parse_options(opts)
        folder, sources = validate(args, text)
        receipt = save(folder, args.tag, text, sources)
    except Refused as e:
        print(f"run_feedback: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"run_feedback: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(receipt))
    else:
        cites = f" with {len(receipt['images'])} image(s)" if receipt["images"] else ""
        print(f"saved {receipt['item_id']} ({receipt['tag']}){cites} to {folder / 'feedback.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
