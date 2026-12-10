import contextlib
import io
import json
import subprocess
import sys

from support import BIN, RepoCase

from core.records import signals
from core.records import state
from commands.run import statecmd
from commands.review import status as status_mod

REASON = "AC-01 needs the shared helper that the spec could not have foreseen"


class StateCase(RepoCase):
    def setUp(self):
        super().setUp()
        self.handoff = self.write("work/handoffs/core/T-1-x.md", "# T-1\n\n## Consumer Summary\n- x\n")
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01", "AC-02"],
                   handoff="work/handoffs/core/T-1-x.md")

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = statecmd.main(self.cfg, list(argv))
        return code, out.getvalue(), err.getvalue()


class Init(StateCase):
    def test_init_writes_state_and_the_active_pointer(self):
        st = state.read(self.cfg, "T-1")
        self.assertEqual(st["status"], "in_progress")
        self.assertEqual(st["loop"], "tdd")
        self.assertEqual(st["acceptance_criteria"], ["AC-01", "AC-02"])
        self.assertEqual(state.active_ticket(self.cfg), "T-1")

    def test_read_finds_the_state_in_another_checkout_of_the_same_layout(self):
        other = self.root / "slot"
        target = state.state_path(self.cfg, "T-1", root=other)
        self.assertEqual(target.relative_to(other), state.state_path(self.cfg, "T-1").relative_to(self.root))
        target.parent.mkdir(parents=True)
        target.write_text(json.dumps({"ticket": "T-1", "status": "paused"}), encoding="utf-8")
        self.assertEqual(state.read(self.cfg, "T-1", root=other)["status"], "paused")
        self.assertEqual(state.read(self.cfg, "T-1")["status"], "in_progress")

    def test_verify_only_area_is_recorded(self):
        state.release(self.cfg, "T-1")
        self.assertEqual(state.init(self.cfg, "T-2", "ops", ["ops/x/**"], ["AC-01"])["loop"], "verify-only")

    def test_init_requires_paths_and_acs(self):
        with self.assertRaises(state.StateError):
            state.init(self.cfg, "T-2", "core", [], ["AC-01"])
        with self.assertRaises(state.StateError):
            state.init(self.cfg, "T-2", "core", ["src/**"], [])

    def test_init_rejects_bad_ids_and_unknown_areas(self):
        for args in [("X-2", "core", ["src/**"], ["AC-01"]),
                     ("T-2", "nope", ["src/**"], ["AC-01"]),
                     ("T-2", "core", ["src/**"], ["AC-1"])]:
            with self.subTest(args=args), self.assertRaises(state.StateError):
                state.init(self.cfg, *args)

    def test_init_refuses_a_non_glob_and_the_denylist(self):
        for bad in ["the relevant files", "whatever", "docs/adr/**", "docs/**", "**", "*.md", ".harness/bin/x.py"]:
            with self.subTest(glob=bad), self.assertRaises(state.StateError):
                state.init(self.cfg, "T-1", "core", [bad], ["AC-01"])

    def test_init_accepts_an_existing_root_file(self):
        self.write("justfile", "x")
        state.init(self.cfg, "T-1", "core", ["justfile"], ["AC-01"])

    def test_cannot_arm_a_second_ticket_while_one_is_armed(self):
        with self.assertRaises(state.StateError):
            state.init(self.cfg, "T-2", "core", ["src/**"], ["AC-01"])

    def test_release_clears_only_its_own_pointer(self):
        self.assertFalse(state.release(self.cfg, "T-9"))
        self.assertTrue(state.release(self.cfg, "T-1"))
        self.assertIsNone(state.active_ticket(self.cfg))


class Amend(StateCase):
    def test_amend_records_glob_reason_agent_and_mirrors(self):
        res = state.amend(self.cfg, "T-1", "src/shared/*.py", REASON, agent_id="a1")
        self.assertTrue(res["mirrored"])
        st = state.read(self.cfg, "T-1")
        self.assertEqual(st["amendments"][0]["agent_id"], "a1")
        self.assertEqual(st["counters"]["amendments"], 1)
        body = self.handoff.read_text()
        self.assertIn("## allowed_paths amendments", body)
        self.assertIn("`src/shared/*.py`", body)

    def test_second_amend_appends_to_the_same_section(self):
        state.amend(self.cfg, "T-1", "src/a/*.py", REASON)
        state.amend(self.cfg, "T-1", "src/b/*.py", REASON)
        body = self.handoff.read_text()
        self.assertEqual(body.count("## allowed_paths amendments"), 1)
        self.assertIn("src/a/*.py", body)
        self.assertIn("src/b/*.py", body)

    def test_the_amendments_section_opens_before_the_post_mortem(self):
        self.handoff.write_text("# T-1\n\n## Agent Outputs\n- v\n\n## Post-mortem\n### Memory queue\n- m\n")
        state.amend(self.cfg, "T-1", "src/a/*.py", REASON)
        state.amend(self.cfg, "T-1", "src/b/*.py", REASON)
        body = self.handoff.read_text()
        self.assertLess(body.index("src/b/*.py"), body.index("## Post-mortem"))
        self.assertTrue(body.endswith("### Memory queue\n- m\n"))

    def test_thin_reason_and_non_glob_are_refused(self):
        with self.assertRaises(state.StateError):
            state.amend(self.cfg, "T-1", "src/x.py", "needed for AC-01")
        with self.assertRaises(state.StateError):
            state.amend(self.cfg, "T-1", "whatever", REASON)

    def test_amend_cannot_reach_the_denylist(self):
        for bad in ["**", "docs/**", "*.md", "scripts/*.sh", ".claude/**", "work/signals/x.jsonl"]:
            with self.subTest(glob=bad), self.assertRaises(state.StateError):
                state.amend(self.cfg, "T-1", bad, REASON)

    def test_budget_is_capped(self):
        for i in range(3):
            state.amend(self.cfg, "T-1", f"src/m{i}/*.py", REASON)
        with self.assertRaises(state.StateError) as ctx:
            state.amend(self.cfg, "T-1", "src/m9/*.py", REASON)
        self.assertIn("budget exhausted", str(ctx.exception))

    def test_duplicate_is_idempotent_and_free(self):
        state.amend(self.cfg, "T-1", "src/x/*.py", REASON)
        res = state.amend(self.cfg, "T-1", "src/x/*.py", REASON)
        self.assertTrue(res["duplicate"])
        self.assertEqual(state.read(self.cfg, "T-1")["counters"]["amendments"], 1)

    def test_globs_fixing_one_break_share_one_slot(self):
        for i in range(3):
            state.amend(self.cfg, "T-1", f"src/t{i}/*.py", REASON, break_id="B1")
        self.assertEqual(state.read(self.cfg, "T-1")["counters"]["amendments"], 1)
        state.amend(self.cfg, "T-1", "src/u/*.py", REASON, break_id="B2")
        state.amend(self.cfg, "T-1", "src/v/*.py", REASON, break_id="B3")
        with self.assertRaises(state.StateError):
            state.amend(self.cfg, "T-1", "src/w/*.py", REASON, break_id="B4")

    def test_break_id_must_be_a_short_token(self):
        with self.assertRaises(state.StateError):
            state.amend(self.cfg, "T-1", "src/x/*.py", REASON, break_id="not a token!")

    def test_amend_without_a_handoff_succeeds_but_says_so(self):
        state.release(self.cfg, "T-1")
        state.init(self.cfg, "T-2", "core", ["src/**"], ["AC-01"])
        self.assertFalse(state.amend(self.cfg, "T-2", "lib/x/*.py", REASON)["mirrored"])

    def test_amend_emits_a_signal_with_the_break(self):
        state.amend(self.cfg, "T-1", "src/x/*.py", REASON, break_id="B1")
        rec = [r for r in signals.load(self.cfg) if r["type"] == "scope_amendment"][-1]
        self.assertEqual(rec["detail"]["break"], "B1")
        self.assertEqual(rec["ticket"], "T-1")

    def test_amend_on_unknown_ticket_raises(self):
        with self.assertRaises(state.StateError):
            state.amend(self.cfg, "T-99", "src/x/*.py", REASON)

    def test_cli_round_trip_and_clean_failure(self):
        code, out, _ = self.cli("amend", "T-1", "--glob", "src/c/*.py", "--reason", REASON, "--break", "B1")
        self.assertEqual(code, 0)
        self.assertIn("granted", out)
        code, _, err = self.cli("amend", "T-1", "--glob", "**", "--reason", REASON)
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", err)


class Status(StateCase):
    def test_transitions(self):
        with self.assertRaises(state.StateError):
            status_mod.set_status(self.cfg, "T-1", "done")
        self.pass_audit()
        status_mod.set_status(self.cfg, "T-1", "in_review")
        status_mod.set_status(self.cfg, "T-1", "done", human_override="the human merged it by hand")
        with self.assertRaises(state.StateError):
            status_mod.set_status(self.cfg, "T-1", "in_progress")

    def test_unknown_status(self):
        with self.assertRaises(state.StateError):
            status_mod.set_status(self.cfg, "T-1", "finished")

    def test_same_status_is_a_no_op(self):
        before = state.read(self.cfg, "T-1")["status_changed_at"]
        status_mod.set_status(self.cfg, "T-1", "in_progress")
        self.assertEqual(state.read(self.cfg, "T-1")["status_changed_at"], before)

    def test_abort_records_reason_and_signal(self):
        status_mod.set_status(self.cfg, "T-1", "aborted", reason="cap hit on AC-02")
        st = state.read(self.cfg, "T-1")
        self.assertEqual(st["abort_reason"], "cap hit on AC-02")
        self.assertEqual(st["aborted_from"], "in_progress")
        self.assertEqual([r for r in signals.load(self.cfg) if r["type"] == "abort"][-1]["ticket"], "T-1")

    def test_implementation_abort_cannot_jump_to_in_review(self):
        status_mod.set_status(self.cfg, "T-1", "aborted")
        self.pass_audit()
        with self.assertRaises(state.StateError):
            status_mod.set_status(self.cfg, "T-1", "in_review")
        status_mod.set_status(self.cfg, "T-1", "in_progress")

    def test_blocked_review_resumes_into_in_review(self):
        self.pass_audit()
        status_mod.set_status(self.cfg, "T-1", "in_review")
        status_mod.set_status(self.cfg, "T-1", "aborted")
        status_mod.set_status(self.cfg, "T-1", "in_review")  # a resume: its audit already passed

    def test_in_review_needs_a_passing_audit(self):
        def audit(**detail):
            signals.emit(self.cfg, "run_audit", "T-1", "close",
                         {"ok": False, "report_only": False, "forced": False, "head": None, "findings": [],
                          **detail})

        for setup, words in ((None, "no h audit"), ({"findings": ["gate_red:G2"]}, "gate_red:G2"),
                             ({"report_only": True, "forced": True}, "did not pass")):
            with self.subTest(words):
                if setup is not None:
                    audit(**setup)
                with self.assertRaises(state.StateError) as caught:
                    status_mod.set_status(self.cfg, "T-1", "in_review")
                self.assertIn(words, str(caught.exception))
        audit(report_only=True)  # the warm-up: report-only, not asked for
        status_mod.set_status(self.cfg, "T-1", "in_review")

    def test_done_needs_a_merged_review_or_the_humans_override(self):
        self.pass_audit()
        status_mod.set_status(self.cfg, "T-1", "in_review")
        for override in (None, "  "):
            with self.subTest(override), self.assertRaises(state.StateError):
                status_mod.set_status(self.cfg, "T-1", "done", human_override=override)
        with self.assertRaises(state.StateError):
            status_mod.set_status(self.cfg, "T-1", "aborted", human_override="no review needed")
        state.record_review(self.cfg, "T-1", {"outcome": "published", "pr": 7, "merged_verified_at": "x"})
        with self.assertRaises(state.StateError) as caught:  # merged: an override would record no bypass
            status_mod.set_status(self.cfg, "T-1", "done", human_override="merged on the forge")
        self.assertIn("needs no --human-override", str(caught.exception))
        status_mod.set_status(self.cfg, "T-1", "done")
        self.assertNotIn("status_override", state.read(self.cfg, "T-1"))
        self.assertEqual([r for r in signals.load(self.cfg) if r["type"] == "status_override"], [])

    def test_the_override_is_kept_and_signalled(self):
        self.pass_audit()
        status_mod.set_status(self.cfg, "T-1", "in_review")
        # Through `h`, which routes `state set-status` to status.py: the CLI is unchanged.
        res = subprocess.run([sys.executable, str(BIN / "h"), "state", "set-status", "T-1", "--status", "done",
                              "--human-override", "merged on the forge"],
                             cwd=self.root, capture_output=True, text=True, timeout=60)
        self.assertEqual((res.returncode, res.stdout), (0, "T-1 -> done\n"), res.stderr)
        self.assertEqual(state.read(self.cfg, "T-1")["status_override"], "merged on the forge")
        (record,) = [r for r in signals.load(self.cfg) if r["type"] == "status_override"]
        self.assertEqual(record["detail"], {"status": "done", "reason": "merged on the forge"})

    def test_expect_cli(self):
        self.assertEqual(self.cli("expect", "T-1", "--status", "in_progress")[0], 0)
        self.assertEqual(self.cli("expect", "T-1", "--status", "in_review")[0], 1)
        self.assertEqual(self.cli("expect", "T-77", "--status", "in_review")[0], 1)


class Counters(StateCase):
    def test_bump(self):
        state.bump(self.cfg, "T-1", "ac_iterations", key="AC-01")
        state.bump(self.cfg, "T-1", "ac_iterations", key="AC-01")
        state.bump(self.cfg, "T-1", "eval_iterations")
        counters = state.read(self.cfg, "T-1")["counters"]
        self.assertEqual(counters["ac_iterations"], {"AC-01": 2})
        self.assertEqual(counters["eval_iterations"], 1)

    def test_show_cli_prints_json(self):
        code, out, _ = self.cli("show")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["ticket"], "T-1")
