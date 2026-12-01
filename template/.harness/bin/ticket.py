"""Tickets: read one, validate the format in code, mirror the approved spec to the tracker.

The ticket-generator skill used to carry its schema as prose (a Pydantic class nothing ran). This
is that schema, executed: ``h ticket validate`` is the generator's exit check.

A ticket is ``<tracker.dir>/<ID>.md`` (default ``work/tickets``): TOML front-matter between ``+++``
lines, then ``## Description``, ``## Scope`` and ``## Acceptance criteria`` with one
``### AC-NN: …`` block per criterion (Given / When / exactly one Then). With ``kind = "local"`` the
file *is* the tracker. With another kind it is the working copy: written at ``/ticket-normalize``
and mirrored by ``h ticket sync``.

Verbs::

    h ticket show <ID>            local, none: print the file · github: gh issue view · otherwise: say how
    h ticket validate [path|ID…]  every *.md under tracker.dir when nothing is given; an ID is
                                  <tracker.dir>/<ID>.md
    h ticket sync <ID>            validate the working copy (it must carry allowed_paths), then
                                  mirror its ACs and allowed_paths (github: one issue comment)

Exit 0 ok, 1 invalid, 2 usage or environment error.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import config

TYPES = frozenset({"story", "task", "bug"})
COMPLEXITY = frozenset({"simple", "medium", "complex"})
REQUIRED = ("id", "title", "type", "area", "traces_to", "complexity")
OPTIONAL = ("dependencies", "labels", "assumptions", "allowed_paths")
SECTIONS = ("Description", "Scope", "Acceptance criteria")
TRACE_RE = re.compile(r"^(FR|NFR|UC)-[A-Za-z0-9][A-Za-z0-9-]*$")
AC_HEAD_RE = re.compile(r"^###\s+(AC-\d{2})\b")
STEP_RE = re.compile(r"^(Given|When|Then|And|But)\b")


class TicketError(ValueError):
    """The ticket file cannot be read at all."""


#: local and none: the ticket file is the record · github: gh · linear-mcp: printed for the MCP
TRACKER_KINDS = ("local", "github", "linear-mcp", "none")
#: Tracker kinds whose record is the ticket file itself.
FILE_IS_RECORD = ("local", "none")


def tracker(cfg) -> dict:
    """``[tracker]``, checked: ``kind`` (one of TRACKER_KINDS) and ``dir``. ``h config`` runs this
    (``config.section_errors``); a bad value raises ``config.ConfigError``."""
    raw = cfg.raw.get("tracker", {})
    if not isinstance(raw, dict):
        raise config.ConfigError("[tracker] must be a table")
    kind, folder = raw.get("kind", "local"), raw.get("dir", "work/tickets")
    if kind not in TRACKER_KINDS:
        raise config.ConfigError(f"tracker.kind must be one of {list(TRACKER_KINDS)}, got {kind!r}")
    if not isinstance(folder, str) or not folder.strip():
        raise config.ConfigError("tracker.dir must be a non-empty path")
    return {"kind": kind, "dir": folder}


def ticket_path(cfg, ticket: str) -> Path:
    return cfg.root / tracker(cfg)["dir"] / f"{ticket}.md"


def parse(text: str) -> tuple[dict, dict[str, str]]:
    """``(front_matter, sections)``. Sections are keyed by their ``## `` heading."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "+++":
        raise TicketError("missing TOML front-matter: the file must start with a '+++' line")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "+++")
    except StopIteration:
        raise TicketError("front-matter is not closed by a second '+++' line") from None
    try:
        front = tomllib.loads("\n".join(lines[1:end]))
    except tomllib.TOMLDecodeError as exc:
        raise TicketError(f"front-matter is not valid TOML: {exc}") from exc
    sections: dict[str, list[str]] = {}
    current = None
    for line in lines[end + 1:]:
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    return front, {k: "\n".join(v) for k, v in sections.items()}


def parse_acs(block: str) -> list[dict]:
    acs, current = [], None
    for line in block.splitlines():
        head = AC_HEAD_RE.match(line.strip())
        if head:
            current = {"id": head.group(1), "steps": []}
            acs.append(current)
            continue
        step = STEP_RE.match(line.strip())
        if step and current is not None:
            current["steps"].append(step.group(1))
    return acs


def _ac_errors(acs: list[dict]) -> list[str]:
    errors = []
    if not acs:
        return ["## Acceptance criteria has no '### AC-NN' block"]
    for index, ac in enumerate(acs, start=1):
        expected = f"AC-{index:02d}"
        if ac["id"] != expected:
            errors.append(f"{ac['id']}: ACs are numbered in order from AC-01; expected {expected}")
        steps = ac["steps"]
        for keyword in ("Given", "When", "Then"):
            if keyword not in steps:
                errors.append(f"{ac['id']}: missing a '{keyword}' step")
        if steps.count("Then") > 1:
            errors.append(f"{ac['id']}: more than one 'Then': one AC is one measurable outcome")
        elif "Then" in steps and steps[steps.index("Then") + 1:]:
            errors.append(f"{ac['id']}: a step after 'Then': one AC is one measurable outcome; split it")
        if "Given" in steps and "When" in steps and steps.index("Given") > steps.index("When"):
            errors.append(f"{ac['id']}: 'Given' must come before 'When'")
    return errors


def _str_list(front: dict, key: str) -> list[str] | None:
    value = front.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        return None
    return value


def validate_text(cfg, text: str, name: str, known_ids: set[str]) -> list[str]:
    try:
        front, sections = parse(text)
    except TicketError as exc:
        return [str(exc)]
    errors = []
    for key in REQUIRED:
        if key not in front:
            errors.append(f"front-matter: '{key}' is required")
    for key in front:
        if key not in REQUIRED and key not in OPTIONAL:
            errors.append(f"front-matter: unknown key '{key}' (typo?)")

    ticket = front.get("id")
    if isinstance(ticket, str):
        if not cfg.is_ticket(ticket):
            errors.append(f"id {ticket!r} does not match project.ticket_pattern")
        if name and name != ticket:
            errors.append(f"id {ticket!r} differs from the file name {name!r}.md")
    elif "id" in front:
        errors.append("id must be a string")
    if "title" in front and not (isinstance(front["title"], str) and front["title"].strip()):
        errors.append("title must be a non-empty string")
    if "type" in front and front["type"] not in TYPES:
        errors.append(f"type must be one of {sorted(TYPES)}")
    if "complexity" in front and front["complexity"] not in COMPLEXITY:
        errors.append(f"complexity must be one of {sorted(COMPLEXITY)}")
    if "area" in front and cfg.areas and front["area"] not in cfg.areas:
        errors.append(f"area {front['area']!r} is not an [areas.*] in config.toml ({sorted(cfg.areas)})")

    if "traces_to" in front:
        traces = _str_list(front, "traces_to")
        if not traces:
            errors.append("traces_to must name at least one FR-/NFR-/UC- id")
        else:
            errors += [f"traces_to: {t!r} is not an FR-/NFR-/UC- id" for t in traces if not TRACE_RE.match(t)]
    for key in OPTIONAL:
        if key in front and _str_list(front, key) is None:
            errors.append(f"{key} must be a list of non-empty strings")
    for dep in _str_list(front, "dependencies") or []:
        if not cfg.is_ticket(dep):
            errors.append(f"dependencies: {dep!r} is not a ticket id")
        elif dep not in known_ids:
            errors.append(f"dependencies: {dep!r} has no ticket file (create blockers first)")
        elif dep == ticket:
            errors.append("dependencies: a ticket cannot depend on itself")
    for line in _str_list(front, "assumptions") or []:
        if not line.startswith("ASSUMPTION:"):
            errors.append(f"assumptions: {line!r} must start with 'ASSUMPTION:'")
    for glob in _str_list(front, "allowed_paths") or []:
        if "/" not in glob and not any(c in glob for c in "*?"):
            errors.append(f"allowed_paths: {glob!r} is not a path glob")

    for section in SECTIONS:
        if section not in sections:
            errors.append(f"missing section '## {section}'")
    if "Acceptance criteria" in sections:
        errors += _ac_errors(parse_acs(sections["Acceptance criteria"]))
    return errors


def _known_ids(cfg) -> set[str]:
    folder = cfg.root / tracker(cfg)["dir"]
    return {p.stem for p in folder.glob("*.md")} if folder.is_dir() else set()


def validate(cfg, paths: list[Path]) -> dict[str, list[str]]:
    known = _known_ids(cfg) | {p.stem for p in paths}
    report = {}
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            report[str(path)] = [f"cannot read: {exc}"]
            continue
        report[str(path)] = validate_text(cfg, text, path.stem, known)
    return report


def _issue_number(ticket: str) -> str:
    digits = re.findall(r"\d+", ticket)
    if not digits:
        raise TicketError(f"{ticket!r} has no number to map to a GitHub issue")
    return digits[-1]


def _gh(*args: str, stdin: str | None = None) -> tuple[int, str]:
    if shutil.which("gh") is None:
        return 2, "gh is not installed"
    proc = subprocess.run(["gh", *args], input=stdin or "", capture_output=True, text=True, check=False)  # noqa: S603,S607
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def mirror_body(front: dict, sections: dict[str, str]) -> str:
    paths = "\n".join(f"- `{p}`" for p in front.get("allowed_paths", []))
    return (f"**Approved spec for {front['id']}** (mirrored by `h ticket sync`; ticket state is the "
            f"source of truth)\n\n### Acceptance criteria\n{sections['Acceptance criteria'].strip()}\n\n"
            f"### allowed_paths\n{paths}\n")


def show(cfg, ticket: str) -> int:
    kind = tracker(cfg)["kind"]
    path = ticket_path(cfg, ticket)
    if kind in FILE_IS_RECORD or path.is_file():
        if not path.is_file():
            print(f"h ticket: no ticket file at {path.relative_to(cfg.root)}", file=sys.stderr)
            return 2
        print(path.read_text(encoding="utf-8"), end="")
        return 0
    if kind == "github":
        rc, out = _gh("issue", "view", _issue_number(ticket), "--json", "title,body,labels,state,url")
        print(out, end="" if rc == 0 else "\n", file=sys.stdout if rc == 0 else sys.stderr)
        return 0 if rc == 0 else 2
    print(f"h ticket: tracker kind {kind!r} has no CLI adapter; read {ticket} through its MCP "
          f"(working copy goes to {path.relative_to(cfg.root)})", file=sys.stderr)
    return 2


def sync(cfg, ticket: str) -> int:
    path = ticket_path(cfg, ticket)
    report = validate(cfg, [path])
    errors = report[str(path)]
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    front, sections = parse(text) if not errors else ({}, {})
    if not errors and not front.get("allowed_paths"):
        errors = ["allowed_paths is missing: write the approved globs into the front-matter first"]
    if errors:
        print(f"h ticket sync: {path.relative_to(cfg.root)} is not ready:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    kind = tracker(cfg)["kind"]
    if kind in FILE_IS_RECORD:
        print(f"{ticket}: tracker kind {kind!r}, the working copy is the record; nothing to mirror")
        return 0
    body = mirror_body(front, sections)
    if kind == "github":
        rc, out = _gh("issue", "comment", _issue_number(ticket), "--body-file", "-", stdin=body)
        print(out.strip() or f"{ticket}: mirrored to GitHub")
        return 0 if rc == 0 else 2
    print(f"{ticket}: tracker kind {kind!r} has no CLI adapter. Post this through its MCP:\n\n{body}")
    return 0


def main(cfg, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="h ticket", description="read, validate and mirror tickets")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show").add_argument("ticket")
    sub.add_parser("validate").add_argument("paths", nargs="*", metavar="path|ID")
    sub.add_parser("sync").add_argument("ticket")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2
    try:
        if args.cmd == "show":
            return show(cfg, args.ticket)
        if args.cmd == "sync":
            return sync(cfg, args.ticket)
        if args.paths:
            paths = []
            for raw in args.paths:
                p = Path(raw) if Path(raw).is_absolute() else cfg.root / raw
                if not p.exists() and cfg.is_ticket(raw):
                    p = ticket_path(cfg, raw)
                paths += sorted(p.glob("*.md")) if p.is_dir() else [p]
        else:
            folder = cfg.root / tracker(cfg)["dir"]
            paths = sorted(folder.glob("*.md")) if folder.is_dir() else []
        paths = [p for p in paths if p.name.lower() != "readme.md"]
        if not paths:
            print("h ticket validate: no ticket files found", file=sys.stderr)
            return 2
        report = validate(cfg, paths)
    except (TicketError, config.ConfigError) as exc:
        print(f"h ticket: {exc}", file=sys.stderr)
        return 2
    bad = {k: v for k, v in report.items() if v}
    for path, errors in report.items():
        rel = Path(path).relative_to(cfg.root) if Path(path).is_relative_to(cfg.root) else path
        print(f"{'FAIL' if errors else 'ok  '} {rel}")
        for error in errors:
            print(f"     - {error}")
    print(f"{len(report) - len(bad)}/{len(report)} valid")
    return 1 if bad else 0
