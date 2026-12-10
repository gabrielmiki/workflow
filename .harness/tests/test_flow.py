"""The dry run: one toy ticket through every mechanical step of the loop, to ``in_review``.

The agent's judgement (writing the ACs, the code, the reviews) is played by the test; everything
the harness enforces runs for real, in the order the commands call it.
"""

import contextlib
import io
import json

from support import GitRepoCase
from test_ticket_gate_cycle import G0B_CONFIG, GOOD

from commands.gates import commit
from commands.gates import gate
from commands.gates import scopecheck
from core.records import state
from commands.review import status as status_mod
from commands.run import ticket
from commands.gates import actrace as trace
from commands.review import verdict

FAIL = "raise SystemExit(1)\n"
PASS = "raise SystemExit(0)\n"


def quiet(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(*args)
    return code, out.getvalue() + err.getvalue()


class DryRun(GitRepoCase):
    config_text = G0B_CONFIG

    def test_one_ticket_reaches_in_review(self):
        ok = lambda step, result: self.assertEqual(result[0], 0, f"{step}: {result[1]}")  # noqa: E731
        self.write("tools/area.py", "raise SystemExit(0)\n")
        self.write("tools/full.py", "raise SystemExit(0)\n")
        self.write("src/shared/tests/__init__.py", "")
        self.commit_all("tools")
        self.git("branch", "-f", "main")

        # ticket-generator: a valid ticket; /ticket-normalize: approved paths, mirrored, armed
        self.write("work/tickets/T-1.md", GOOD.replace("dependencies = []",
                                                       'dependencies = []\nallowed_paths = ["src/app/**"]'))
        ok("validate", quiet(ticket.main, self.cfg, ["validate"]))
        ok("sync", quiet(ticket.main, self.cfg, ["sync", "T-1"]))
        handoff = "work/handoffs/core/T-1-check-in.md"
        self.write(handoff, "# T-1\n\n## Consumer Summary\n- x\n\n## Post-mortem\n- TODO\n")
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01", "AC-02"], handoff=handoff)
        self.assertEqual(verdict.missing(self.cfg, "T-1", ["tdd-reviewer"])[1], ["tdd-reviewer"])
        verdict.file_verdict(self.cfg, "T-1", "tdd-reviewer", {"verdict": "READY", "mode": "plan"})
        ok("require plan", quiet(verdict.main, self.cfg, ["require", "T-1", "tdd-reviewer", "--phase", "normalize"]))

        # /ac-red
        state.set_phase(self.cfg, "T-1", "red")
        for n in (1, 2):
            self.write(f"src/app/tests/test_ac{n}.py", f"# @ac(T-1:AC-0{n})\n" + FAIL)
        ok("RED", quiet(trace.main, self.cfg, ["T-1", "--expect", "red"]))

        # /ac-green, one AC at a time, through the gated commit
        state.set_phase(self.cfg, "T-1", "green")
        for n in (1, 2):
            self.write(f"src/app/feature{n}.py", "ok\n")
            self.write(f"src/app/tests/test_ac{n}.py", f"# @ac(T-1:AC-0{n})\n" + PASS)
            ok(f"AC-0{n}", quiet(trace.main, self.cfg, ["T-1", "--ac", f"AC-0{n}"]))
            ok(f"commit AC-0{n}", quiet(commit.main, self.cfg, ["T-1", "-m", f"feat(core): AC-0{n}", "--",
                                                               f"src/app/feature{n}.py", f"src/app/tests/test_ac{n}.py"]))

        # gates, cheapest first
        ok("G0", quiet(trace.main, self.cfg, ["T-1"]))
        ok("G0-scope", quiet(scopecheck.main, self.cfg, ["T-1", "--base", "main"]))
        ok("G0b", quiet(gate.main, self.cfg, ["g0b", "T-1", "--base", "main"]))
        state.set_phase(self.cfg, "T-1", "g2")
        verdict.file_verdict(self.cfg, "T-1", "tdd-reviewer", {"verdict": "READY", "mode": "final"})
        ok("require g2", quiet(verdict.main, self.cfg, ["require", "T-1", "tdd-reviewer", "--phase", "g2"]))
        ok("G2", quiet(gate.main, self.cfg, ["full", "T-1"]))

        # /ticket-close
        ok("scope at close", quiet(scopecheck.main, self.cfg, ["T-1", "--base", "main"]))
        self.pass_audit()
        status_mod.set_status(self.cfg, "T-1", "in_review")

        final = state.read(self.cfg, "T-1")
        self.assertEqual(final["status"], "in_review")
        self.assertTrue(all(final["gates"][g]["ok"] for g in ("G0", "G0-scope", "G0b", "G2")),
                        json.dumps(final["gates"], indent=1))
        self.assertEqual(self.git("log", "--format=%s", "main..HEAD").split("\n")[:2],
                         ["feat(core): AC-02", "feat(core): AC-01"])
        self.assertIn("agent-json:", (self.root / handoff).read_text())
        self.assertEqual(self.git("status", "--porcelain", "--", "work/tickets").strip()[:2], "??")
