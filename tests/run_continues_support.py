"""Shared by the WF-132 tests: read a command's text under ``template/.claude/commands/``.

``section(name, heading)`` is the text from ``heading`` to the next heading of the same or a higher level
(or the end of the file), fenced code blocks skipped; it fails if the heading is missing or appears
twice. ``exception_paragraph(text)`` is the one paragraph, its lines joined by single spaces, that starts
with "Under `/ticket-run`"; it fails if there is none or more than one."""

import re
import unittest
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "template"
COMMANDS = TEMPLATE / ".claude" / "commands"
MARK = "Under `/ticket-run`"

# The closing stop of each command, word for word, and the command its exception goes on to (AC-05).
STOPS = {
    "ticket-load.md": ("Write no code. Stop after the summary.", "`/ticket-normalize <ID>`"),
    "ticket-normalize.md": ("Stop after Step 5.", "`/ac-red <ID>`"),
    "ac-red.md": ("Report the AC → test mapping and stop. Write no production code.", "`/ac-green <ID>"),
}
SECTIONS = {
    "ticket-load.md": "## 5. Summary, then stop",
    "ticket-normalize.md": "## Step 5: The handoff",
    "ac-red.md": "## 3. Review the tests (tdd-reviewer, RED mode)",
}

_HEADING = re.compile(r"^(#{1,6}) ")


class TextError(AssertionError):
    pass


def read(name: str) -> str:
    return (COMMANDS / name).read_text(encoding="utf-8")


def _lines_outside_fences(text: str):
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
            yield line, False
            continue
        yield line, not fenced


def section(name: str, heading: str) -> str:
    lines = list(_lines_outside_fences(read(name)))
    starts = [i for i, (line, live) in enumerate(lines) if live and line.rstrip() == heading]
    if len(starts) != 1:
        raise TextError(f"{name}: heading {heading!r} found {len(starts)} times, expected once")
    level = len(_HEADING.match(heading).group(1))
    out = []
    for line, live in lines[starts[0] + 1:]:
        m = _HEADING.match(line) if live else None
        if m and len(m.group(1)) <= level:
            break
        out.append(line)
    return "\n".join(out)


def paragraphs(text: str) -> list[str]:
    return [" ".join(p.split()) for p in re.split(r"\n\s*\n", text) if p.strip()]


def exception_paragraph(text: str) -> str:
    found = [p for p in paragraphs(text) if p.startswith(MARK)]
    if len(found) != 1:
        raise TextError(f"expected one paragraph starting with {MARK!r}, found {len(found)}")
    return found[0]


def flat(text: str) -> str:
    """The text with every run of whitespace made one space, so a sentence wrapped over lines is found."""
    return " ".join(text.split())


class CommandCase(unittest.TestCase):
    """Assertions shared by AC-01..03: the exception paragraph comes after the closing stop and holds
    every pinned literal."""

    def paragraph_after_stop(self, name: str) -> str:
        text = section(name, SECTIONS[name])
        stop = STOPS[name][0]
        para = exception_paragraph(text)
        body = flat(text)
        self.assertIn(stop, body, f"{name}: the closing stop is gone")
        self.assertLess(body.index(stop), body.index(para), f"{name}: the exception comes before the stop")
        return para

    def assert_holds(self, para: str, *literals: str):
        for literal in literals:
            self.assertIn(literal, para, f"missing {literal!r} in: {para}")
