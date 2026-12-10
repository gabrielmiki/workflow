"""`h audit` checks the run's claims against what the harness recorded."""

import contextlib
import io
import json
import os
import unittest
from pathlib import Path

from support import GitRepoCase

from commands.review import audit
from commands.run import retro
from core.records import signals
from core.records import state
from commands.review import status as status_mod
from commands.review import verdict

TEMPLATE = Path(__file__).resolve().parents[2]
TABLE = "| AC-01 | `src/app/tests/test_a.py` |\n"
REASON = "a source scan with no runtime surface; a probe command for it would make it observable"


class AuditCase(GitRepoCase):
    def setUp(self):
        super().setUp()
        self.write("src/app/tests/test_a.py", "# @ac(T-1:AC-01)\nraise SystemExit(0)\n")
        self.commit_all("test")
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"], proof_routes={"AC-01": "probe"})

    def production_commit(self, when="2020-01-01T00:00:00+00:00"):
        self.write("src/app/a.py", f"x = {when!r}\n")
        os.environ["GIT_AUTHOR_DATE"] = when
        try:
            self.git("add", "src/app/a.py")
            self.git("commit", "-qm", "feat")
        finally:
            del os.environ["GIT_AUTHOR_DATE"]

    def green(self, *gates):
        for gate in gates or ("G0", "G0-scope", "G0b", "G2"):
            state.record_gate(self.cfg, "T-1", gate, {"ok": True})

    def g1(self, verdict_="PASS", routes=None, sources=("probe",), status="pass"):
        routes = routes or {"AC-01": {"route": "probe", "sources": list(sources)}}
        signals.emit(self.cfg, "agent_verdict", "T-1", phase="g1", detail={
            "agent_type": "runtime-evaluator", "verdict": verdict_, "evidence_sources": list(sources),
            "ac_status": {ac: status for ac in routes}, "ac_routes": routes})

    def run_audit(self, body=TABLE):
        return audit.audit(self.cfg, "T-1", body, base="main")

    def checks(self, result):
        return sorted(f"{f['check']}:{f['gate']}" for f in result["findings"])


class Gates(AuditCase):
    def test_a_clean_run(self):
        self.production_commit()
        self.green()
        self.g1()
        result = self.run_audit()
        self.assertTrue(result["ok"], result["findings"])

    def test_missing_red_and_stale_gates(self):
        self.production_commit("2099-01-01T00:00:00+00:00")  # newer than every gate record
        self.green("G0", "G0-scope", "G2")
        state.record_gate(self.cfg, "T-1", "G2", {"ok": False})
        result = self.run_audit()
        self.assertIn("gate_not_run:G0b", self.checks(result))
        self.assertIn("gate_not_run:G1", self.checks(result))
        self.assertIn("gate_red:G2", self.checks(result))
        self.assertIn("gate_stale:G0", self.checks(result))

    def test_a_hand_filed_g1_does_not_count(self):
        self.production_commit()
        self.green()
        verdict.file_verdict(self.cfg, "T-1", "runtime-evaluator", {"verdict": "PASS"})  # h verdict file
        self.assertIn("gate_not_run:G1", self.checks(self.run_audit()))
        self.assertEqual(state.read(self.cfg, "T-1")["verdicts"][-1]["via"], "file")

    def test_prepare_must_come_before_g1_when_configured(self):
        self.cfg.raw["runtime"]["prepare"] = "true"
        self.production_commit()
        self.green()
        self.g1()
        self.assertIn("prepare_missing:G1", self.checks(self.run_audit()))
        state.record_gate(self.cfg, "T-1", "G1-prepare", {"ok": True})
        self.g1()
        self.assertNotIn("prepare_missing:G1", self.checks(self.run_audit()))

    def test_only_tests_and_docs_changed_is_never_stale(self):
        self.green()
        self.g1()
        self.write("docs/notes.md", "x")
        os.environ["GIT_AUTHOR_DATE"] = "2099-01-01T00:00:00+00:00"
        try:
            self.commit_all("docs")
        finally:
            del os.environ["GIT_AUTHOR_DATE"]
        self.assertTrue(self.run_audit()["ok"])


class G1Routes(AuditCase):
    def setUp(self):
        super().setUp()
        self.production_commit()
        self.green()

    def rearm(self, routes, reasons=None):
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"], proof_routes=routes, route_reasons=reasons or {})
        self.green()

    def test_a_probe_ac_needs_probe_evidence(self):
        self.g1(sources=("test",))
        self.assertIn("g1_not_by_route:G1", self.checks(self.run_audit()))

    def test_judged_by_another_route(self):
        self.g1(routes={"AC-01": {"route": "pin+mutant", "sources": ["mutant"]}})
        self.assertIn("was judged by pin+mutant", self.run_audit()["findings"][0]["detail"])

    def test_pin_mutant_needs_a_killed_record(self):
        self.rearm({"AC-01": "pin+mutant"})
        self.g1(routes={"AC-01": {"route": "pin+mutant", "sources": ["mutant", "test"]}}, sources=("mutant",))
        self.assertIn("no killed result", self.run_audit()["findings"][0]["detail"])
        state.record_gate(self.cfg, "T-1", "mutant:AC-01", {"ok": True, "result": "killed"})
        self.assertTrue(self.run_audit()["ok"])

    def test_none_is_an_accepted_gap(self):
        self.rearm({"AC-01": "none"}, {"AC-01": REASON})
        self.g1(routes={}, sources=(), status="accepted_gap")
        result = self.run_audit()
        self.assertTrue(result["ok"], result["findings"])
        self.assertEqual(result["exceptions"][0]["check"], "accepted_gap")

    def test_blocked_with_an_answered_g1_pause_is_an_exception(self):
        self.g1("BLOCKED")
        self.assertIn("gate_red:G1", self.checks(self.run_audit()))
        pause = signals.emit(self.cfg, "human_pause", "T-1", phase="g1",
                             detail={"class": "technical", "question": "go on without G1?"})["id"]
        self.assertIn("gate_red:G1", self.checks(self.run_audit()))  # not answered yet
        signals.resolve(self.cfg, pause, "go on")
        result = self.run_audit()
        self.assertTrue(result["ok"], result["findings"])
        self.assertEqual(result["exceptions"][0]["pause"], pause)

    def test_a_blank_answer_to_a_g1_pause_is_no_exception(self):
        self.g1("BLOCKED")
        pause = signals.emit(self.cfg, "human_pause", "T-1", phase="g1",
                             detail={"class": "technical", "question": "go on without G1?"})["id"]
        signals.emit(self.cfg, "resolution", "-", detail={"ref": pause, "resolution": " "})
        self.assertIn("gate_red:G1", self.checks(self.run_audit()))

    def test_without_routes_a_pass_needs_a_probe(self):
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])
        self.green()
        self.g1(routes={}, sources=("test",))
        self.assertIn("g1_no_probe:G1", self.checks(self.run_audit()))


class EvidenceTable(AuditCase):
    def setUp(self):
        super().setUp()
        self.production_commit()
        self.green()
        self.g1()

    def test_missing_and_mismatched_tables(self):
        self.assertIn("evidence_missing:G0", self.checks(self.run_audit("no table here")))
        wrong = "| AC-01 | `src/app/tests/test_other.py::test_x` |\n"
        self.assertIn("evidence_mismatch:G0", self.checks(self.run_audit(wrong)))


class Cli(AuditCase):
    def cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = audit.main(self.cfg, list(argv))
        return code, json.loads(out.getvalue())

    def test_warm_up_reports_then_blocks_and_records_a_signal(self):
        body = self.write("body.md", "no table")
        code, result = self.cli("T-1", "--pr-body", str(body), "--base", "main")
        self.assertEqual((code, result["report_only"]), (0, True))
        for other in ("T-7", "T-8", "T-9"):
            signals.emit(self.cfg, "run_audit", other, detail={"ok": True})
        code, result = self.cli("T-1", "--pr-body", str(body), "--base", "main")
        self.assertEqual((code, result["report_only"]), (1, False))
        rec = [r for r in signals.load(self.cfg) if r["type"] == "run_audit" and r["ticket"] == "T-1"][-1]
        self.assertIn("evidence_missing:G0", rec["detail"]["findings"])
        self.assertEqual(retro.summarize(signals.load(self.cfg))["run_audits"]["count"], 5)

    def test_in_review_needs_this_audit_at_this_head(self):
        body = self.write("body.md", "no table")
        self.assertEqual(self.cli("T-1", "--pr-body", str(body), "--base", "main")[0], 0)  # the warm-up
        self.write("src/app/late.py", "x = 1\n")
        self.commit_all("a commit after the audit")
        with self.assertRaises(state.StateError) as caught:
            status_mod.set_status(self.cfg, "T-1", "in_review")
        self.assertIn("not on HEAD", str(caught.exception))
        self.cli("T-1", "--pr-body", str(body), "--base", "main", "--report-only")
        with self.assertRaises(state.StateError):  # asked for: it does not pass
            status_mod.set_status(self.cfg, "T-1", "in_review")
        self.cli("T-1", "--pr-body", str(body), "--base", "main")
        status_mod.set_status(self.cfg, "T-1", "in_review")

    def test_cannot_audit_is_exit_2_even_report_only(self):
        code, result = self.cli("T-9", "--pr-body", "-", "--report-only")  # refused before stdin is read
        self.assertEqual(code, 2)
        self.assertIn("error", result)


class Run(AuditCase):
    """The verdict without argv: what the record says and what the command exits."""

    def test_the_record_carries_the_whole_verdict(self):
        body = lambda: "no table"  # noqa: E731
        warm = audit.run(self.cfg, "T-1", body, base="main")
        self.assertEqual((warm["report_only"], warm["forced"], audit.exit_code(warm)), (True, False, 0))
        self.assertIn("warm-up", warm["note"])
        self.assertIsNone(audit.not_passing(self.cfg, "T-1"))
        forced = audit.run(self.cfg, "T-1", body, base="main", forced=True)
        self.assertEqual((forced["report_only"], forced["forced"], audit.exit_code(forced)), (True, True, 0))
        self.assertIn("did not pass", audit.not_passing(self.cfg, "T-1"))

    def test_the_body_is_not_read_for_a_ticket_that_is_not_armed(self):
        def body():
            raise AssertionError("read")
        result = audit.run(self.cfg, "T-9", body)
        self.assertEqual(audit.exit_code(result), 2)
        self.assertIn("no armed state", result["error"])


class Prompt(unittest.TestCase):
    def test_close_audits_before_pushing(self):
        text = (TEMPLATE / ".claude/commands/ticket-close.md").read_text(encoding="utf-8")
        self.assertLess(text.index("h audit <ID>"), text.index("**Push and open the PR**"))
