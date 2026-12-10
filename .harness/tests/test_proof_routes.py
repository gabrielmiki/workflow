"""A proof route per AC, h mutant, h gate prepare, the evaluator's route record."""

import contextlib
import datetime
import io
import json
import textwrap
import unittest
from pathlib import Path

from support import GitRepoCase, RepoCase

from core.tools import clock
from commands.gates import gate
from core.rules import gates
from commands.gates import mutant
from core.rules import proofs
from core.records import signals
from core.records import state
from commands.run import statecmd
from commands.review import verdict

TEMPLATE = Path(__file__).resolve().parents[2]
HANDOFF = "work/handoffs/core/T-1-x.md"
REASON = "a source scan with no runtime surface; a probe command for it would make it observable"


def quiet(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(*args)
    return code, out.getvalue(), err.getvalue()


class Routes(RepoCase):
    def parse(self, acs, reasons=()):
        return state.parse_acs(self.cfg, list(acs), list(reasons))

    def test_every_ac_needs_a_known_route_when_runtime_is_configured(self):
        self.assertEqual(self.parse(["AC-01=probe", "AC-02=none"], [f"AC-02={REASON}"]),
                         (["AC-01", "AC-02"], {"AC-01": "probe", "AC-02": "none"}, {"AC-02": REASON}))
        for acs, reasons in ((["AC-01"], ()), (["AC-01=guess"], ()), (["AC-01=none"], ()),
                             (["AC-01=none"], ["AC-01=too short"]), (["AC-01=probe"], [f"AC-01={REASON}"]),
                             (["AC-01=probe"], [f"AC-09={REASON}"]), (["AC-01=probe", "AC-01=none"], ())):
            with self.subTest(acs=acs, reasons=reasons), self.assertRaises(state.StateError):
                self.parse(acs, reasons)

    def test_without_runtime_routes_are_optional_and_probe_is_refused(self):
        del self.cfg.raw["runtime"]
        self.assertEqual(self.parse(["AC-01"]), (["AC-01"], None, {}))
        self.assertEqual(self.parse(["AC-01=pin+mutant"])[1], {"AC-01": "pin+mutant"})
        with self.assertRaises(state.StateError):
            self.parse(["AC-01=probe"])
        with self.assertRaises(state.StateError):
            self.parse(["AC-01=pin+mutant", "AC-02"])  # all or none

    def test_cli_records_the_routes(self):
        code, out, _ = quiet(statecmd.main, self.cfg, ["init", "T-1", "--area", "core", "--allowed-path", "src/**",
                                                    "--ac", "AC-01=probe", "--ac", "AC-02=none",
                                                    "--route-reason", f"AC-02={REASON}"])
        self.assertEqual(code, 0)
        self.assertIn("AC-01=probe, AC-02=none", out)
        st = state.read(self.cfg, "T-1")
        self.assertEqual((st["proof_routes"], st["route_reasons"]),
                         ({"AC-01": "probe", "AC-02": "none"}, {"AC-02": REASON}))
        self.assertEqual(quiet(statecmd.main, self.cfg, ["init", "T-2", "--area", "core", "--allowed-path",
                                                      "src/**", "--ac", "AC-01"])[0], 2)


PIN = textwrap.dedent("""\
    # @ac(T-1:AC-01)
    import sys
    sys.path.insert(0, "src")
    from app.rules import LIMIT
    raise SystemExit(0 if LIMIT == 3 else 1)
    """)
BREAK = textwrap.dedent("""\
    --- a/src/app/rules.py
    +++ b/src/app/rules.py
    @@ -1 +1 @@
    -LIMIT = 3
    +LIMIT = 4
    """)


class Mutant(GitRepoCase):
    def setUp(self):
        super().setUp()
        self.write("src/app/rules.py", "LIMIT = 3\n")
        self.write("src/app/tests/test_limit.py", PIN)
        self.commit_all("pin")
        self.write(HANDOFF, "# T-1\n")
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"], handoff=HANDOFF,
                   proof_routes={"AC-01": "pin+mutant"}, route_reasons={})

    def save(self, text=BREAK, name="T-1-AC-01-limit.diff"):
        return str(self.write(f"work/handoffs/core/mutants/{name}", text).relative_to(self.root))

    def run_mutant(self, diff, test="src/app/tests/test_limit.py"):
        code, out, _ = quiet(mutant.main, self.cfg, ["T-1", "--ac", "AC-01", "--diff", diff, "--test", test])
        return code, json.loads(out)

    def test_a_break_the_pin_catches_is_killed_and_recorded(self):
        code, result = self.run_mutant(self.save())
        self.assertEqual((code, result["result"]), (0, "killed"), result)
        self.assertEqual((self.root / "src/app/rules.py").read_text(), "LIMIT = 3\n")  # real checkout untouched
        gate_rec = state.read(self.cfg, "T-1")["gates"]["mutant:AC-01"]
        self.assertEqual((gate_rec["ok"], gate_rec["result"]), (True, "killed"))
        self.assertNotIn("h-mutant-", self.git("worktree", "list"))

    def test_survived_does_not_apply_and_baseline_red(self):
        harmless = BREAK.replace("+LIMIT = 4", "+LIMIT = 3  # same value")
        self.assertEqual(self.run_mutant(self.save(harmless, "a.diff"))[1]["result"], "survived")
        stale = BREAK.replace("-LIMIT = 3", "-LIMIT = 9")
        self.assertEqual(self.run_mutant(self.save(stale, "b.diff"))[1]["result"], "does_not_apply")
        self.write("src/app/rules.py", "LIMIT = 5\n")
        self.commit_all("red baseline")
        self.assertEqual(self.run_mutant(self.save(BREAK, "c.diff"))[1]["result"], "baseline_red")

    def test_a_crash_is_broken_not_killed(self):
        crash = BREAK.replace("+LIMIT = 4", "+LIMIT = (")
        self.cfg.raw["mutant"] = {"run": "python3 tools/runner.py {test}", "fail_exit_codes": [7]}
        self.assertEqual(self.run_mutant(self.save(crash))[1]["result"], "broken")

    def test_a_break_that_leaves_no_test_to_run_is_broken_not_survived(self):
        # The runner finds the test only while the limit is 3: after the break it runs nothing and exits 0.
        self.cfg.raw["mutant"] = {"run": "if grep -q 'LIMIT = 3' src/app/rules.py; "
                                         "then python3 tools/runner.py {test}; else echo 'collected 0 items'; fi"}
        self.assertEqual(self.run_mutant(self.save())[1]["result"], "broken")

    def test_the_ac_runner_gets_the_same_placeholders_as_in_g0(self):
        self.cfg.raw["ac"]["run"] = "test {ticket} = T-1 && python3 tools/runner.py {files}"
        self.assertEqual(self.run_mutant(self.save())[1]["result"], "killed")

    def test_a_runner_that_ran_no_test_has_a_red_baseline(self):
        self.cfg.raw["ac"]["run"] = "echo 'collected 0 items' {files}"
        self.assertEqual(self.run_mutant(self.save())[1]["result"], "baseline_red")

    def test_refusals(self):
        test_edit = BREAK.replace("src/app/rules.py", "src/app/tests/test_limit.py")
        harness_edit = BREAK.replace("src/app/rules.py", ".harness/config.toml")
        for diff in (self.save(test_edit, "t.diff"), self.save(harness_edit, "h.diff"),
                     str(self.write("elsewhere/x.diff", BREAK).relative_to(self.root))):
            with self.subTest(diff=diff):
                code, result = self.run_mutant(diff)
                self.assertEqual((code, result["result"]), (2, "refused"))
        self.assertEqual(self.run_mutant(self.save(), test="../outside.py")[1]["result"], "refused")


class Prepare(GitRepoCase):
    def setUp(self):
        super().setUp()
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])

    def test_runs_up_then_prepare_and_records_it(self):
        self.cfg.raw["runtime"] = {"probe": "echo p", "up": "echo up >> .harness/run/order",
                                   "prepare": "echo prepare >> .harness/run/order"}
        code, _, _ = quiet(gate.main, self.cfg, ["prepare", "T-1"])
        self.assertEqual(code, 0)
        self.assertEqual((self.root / ".harness/run/order").read_text().split(), ["up", "prepare"])
        self.assertTrue(state.read(self.cfg, "T-1")["gates"]["G1-prepare"]["ok"])

    def test_a_failed_prepare_is_red_and_nothing_configured_passes(self):
        self.cfg.raw["runtime"] = {"probe": "echo p", "prepare": "exit 3"}
        self.assertEqual(quiet(gate.main, self.cfg, ["prepare", "T-1"])[0], 1)
        self.cfg.raw["runtime"] = {"probe": "echo p"}
        self.assertEqual(quiet(gate.main, self.cfg, ["prepare", "T-1"])[0], 0)


class EvaluatorRecord(RepoCase):
    def test_routes_and_sources_per_ac(self):
        obj = {"verdict": "PASS", "ac_results": [
            {"ac": "AC-01", "route": "probe", "status": "pass", "evidence": [{"source": "probe"}]},
            {"ac": "AC-02", "route": "pin+mutant", "status": "pass",
             "evidence": [{"source": "test"}, {"source": "mutant"}]},
            {"ac": "AC-03", "status": "pass", "evidence": [{"source": "test"}]}]}
        summary = proofs.summarize_verdict(obj)
        self.assertEqual(summary["evidence_sources"], ["mutant", "probe", "test"])
        self.assertEqual(summary["ac_routes"], {"AC-01": {"route": "probe", "sources": ["probe"]},
                                                "AC-02": {"route": "pin+mutant", "sources": ["mutant", "test"]}})
        self.assertEqual(summary["ac_status"]["AC-03"], "pass")

    def test_the_hook_attaches_it_to_the_evaluators_verdict(self):
        self.write(HANDOFF, "# T-1\n\n## Post-mortem\n")
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"], handoff=HANDOFF)
        body = {"verdict": "PASS", "ac_results": [{"ac": "AC-01", "route": "probe", "status": "pass",
                                                   "evidence": [{"source": "probe"}]}]}
        entry = {"type": "assistant", "message": {"content": [{"type": "text", "text": json.dumps(body)}]}}
        self.write("t/agent-e.jsonl", json.dumps(entry))
        self.write("t/agent-e.meta.json", json.dumps({"agentType": "runtime-evaluator"}))
        verdict.hook(self.cfg, json.dumps({"agent_id": "e", "agent_transcript_path": str(self.root / "t/agent-e.jsonl")}))
        rec = [r for r in signals.load(self.cfg) if r["type"] == "agent_verdict"][-1]
        self.assertEqual(rec["detail"]["ac_routes"], {"AC-01": {"route": "probe", "sources": ["probe"]}})


class PromptRules(unittest.TestCase):
    def read(self, rel):
        return (TEMPLATE / rel).read_text(encoding="utf-8")

    def test_the_route_is_declared_reviewed_approved_and_judged(self):
        self.assertIn("Proof: <route>", self.read(".claude/commands/ticket-normalize.md"))
        self.assertIn("--ac AC-01=probe", self.read(".claude/commands/ticket-normalize.md"))
        self.assertIn("route_plausible", self.read(".claude/agents/tdd-reviewer.md"))
        evaluator = self.read(".claude/agents/runtime-evaluator.md")
        self.assertIn("h mutant", evaluator)
        self.assertIn("accepted_gap", evaluator)
        run = self.read(".claude/commands/ticket-run.md")
        self.assertLess(run.index("h gate prepare"), run.index("Then invoke **runtime-evaluator**"))


class Judgement(RepoCase):
    """proofs.py through its own interface: a declaration, and one AC's proof."""

    def test_a_declaration_names_its_first_problem(self):
        ok = proofs.declaration_error(["AC-01", "AC-02"], {"AC-01": "probe", "AC-02": "none"},
                                      {"AC-02": "x" * proofs.MIN_REASON_CHARS}, runtime=True)
        self.assertIsNone(ok)
        cases = {
            "no proof route": (["AC-01"], {}, {}, True),
            "unknown proof route": (["AC-01"], {"AC-01": "vibes"}, {}, True),
            "needs [runtime]": (["AC-01"], {"AC-01": "probe"}, {}, False),
            "route none needs": (["AC-01"], {"AC-01": "none"}, {"AC-01": "short"}, True),
            "not an AC": (["AC-01"], {"AC-01": "probe"}, {"AC-09": "x" * 30}, True),
            "route is not none": (["AC-01"], {"AC-01": "probe"}, {"AC-01": "x" * 30}, True),
        }
        for words, args in cases.items():
            with self.subTest(words):
                self.assertIn(words, proofs.declaration_error(*args))

    def test_a_pin_needs_a_fresh_killed_mutant(self):
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])
        reported = {"route": "pin+mutant", "sources": ["mutant", "test"]}

        def why(since=None):
            mutant_run = gates.last(state.read(self.cfg, "T-1"), "mutant:AC-01")
            return proofs.unproven("AC-01", "pin+mutant", "pass", reported, mutant_run, since)

        self.assertIn("no killed result", why())
        state.record_gate(self.cfg, "T-1", "mutant:AC-01", {"ok": True, "result": "killed"})
        self.assertIsNone(why())
        later = clock.now() + datetime.timedelta(minutes=5)
        self.assertIn("older than the last production commit", why(later))
        only_mutant = {"route": "pin+mutant", "sources": ["mutant"]}
        self.assertIn("has no test evidence", proofs.unproven("AC-01", "pin+mutant", "pass", only_mutant, None, None))
        self.assertIn("judged by probe", proofs.unproven("AC-01", "pin+mutant", "pass", {"route": "probe"}, None, None))
        self.assertIn("must be accepted_gap", proofs.unproven("AC-01", "none", "pass", None, None, None))
