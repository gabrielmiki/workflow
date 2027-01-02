"""Shared fixture for WF-182: G0b's test-directory selection on a real git repo. Stdlib unittest only."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path

from support import GitRepoCase

from commands.gates import gate
from core.records import state

CORE = '[areas.core]\npaths = ["src/**"]\nloop  = "tdd"\n'
# the area command logs the directories it receives, one per line
AREA = """import sys, pathlib
log = pathlib.Path(".harness/run/area.log")
log.parent.mkdir(parents=True, exist_ok=True)
log.write_text(chr(10).join(sys.argv[1:]))
"""


def g0b_config(areas: str, area_always: list[str] | None = None) -> str:
    """The shared git config with ``areas`` in place of the catch-all core area, and a logging G0b."""
    base = GitRepoCase.config_text
    assert CORE in base, "support.CONFIG changed: the core area block is not where WF-182 expects it"
    gates = '[gates]\narea = "python3 tools/area.py {area_dirs}"\n'
    if area_always is not None:
        gates += f"area_always = {json.dumps(area_always)}\n"
    return base.replace(CORE, areas, 1).replace("[gates]\n", gates, 1)


class G0bCase(GitRepoCase):
    """A repo on ``feature`` cut from ``main``; ``dirs`` are created and committed before the cut."""

    dirs: tuple[str, ...] = ()
    area: str = "core"
    allowed: tuple[str, ...] = ("src/**",)

    def setUp(self) -> None:
        super().setUp()
        self.write("tools/area.py", AREA)
        for d in self.dirs:
            self.write(f"{d}/__init__.py", "")
        self.commit_all("fixture")
        self.git("branch", "-f", "main")
        state.init(self.cfg, "T-1", self.area, list(self.allowed), ["AC-01"])

    def change(self, rel: str) -> None:
        self.write(rel, "x = 1\n")
        self.commit_all("change")

    def run_g0b(self) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = gate.main(self.cfg, ["g0b", "T-1", "--base", "main"])
        return code, out.getvalue(), err.getvalue()

    def area_log(self) -> Path:
        return self.root / ".harness/run/area.log"

    def received(self) -> list[str]:
        """The directories the area command received, in order."""
        return self.area_log().read_text().split("\n")

    def record(self) -> dict:
        return state.read(self.cfg, "T-1")["gates"]["G0b"]
