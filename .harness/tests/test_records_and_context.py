"""The AC attempt counter, phase history, pauses and follow-ups, verdict signals, quiet
output and the context hook."""

import contextlib
import io
import json

from support import GitRepoCase, RepoCase

from commands.gates import commit
from commands.hooks import context
from commands.gates import quiet
from commands.run import render
from commands.run import retro
from core.records import runs
from commands.run import signalcmd
from core.records import signals
from core.records import state
from commands.review import verdict

PASS = "raise SystemExit(0)\n"
FAIL = "print('FAILED test_a.py::test_x - AssertionError: boom')\nraise SystemExit(1)\n"


def run(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(*args)
    return code, out.getvalue(), err.getvalue()


def of_type(cfg, kind, store=None):
    return [r for r in signals.load(cfg, [store] if store else None) if r["type"] == kind]


class AttemptCounter(GitRepoCase):
    config_text = GitRepoCase.config_text + '\n[caps]\nac_iterations = 2\n'

    def setUp(self):
        super().setUp()
        self.write("src/app/a.py", "ok\n")
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])

    def commit(self, *argv):
        return run(commit.main, self.cfg, list(argv))

    def counters(self):
        return state.read(self.cfg, "T-1")["counters"]

    def test_red_tests_spend_an_attempt_and_the_cap_exits_3(self):
        self.write("src/app/tests/test_a.py", "# @ac(T-1:AC-01)\n" + FAIL)
        code, out, err = self.commit("T-1", "--ac", "AC-01", "-m", "x", "--", "src/app/a.py")
        self.assertEqual(code, 1, out + err)
        self.assertIn("attempt 1/2", err)
        self.assertIn("FAILED test_a.py::test_x", out)  # the cause line, not the whole log
        code, _, err = self.commit("T-1", "--ac", "AC-01", "-m", "x", "--", "src/app/a.py")
        self.assertEqual(code, commit.EXIT_CAP)
        self.assertIn("ABORT", err)
        self.assertEqual(self.counters()["ac_iterations"], {"AC-01": 2})
        rows = of_type(self.cfg, "ac_iteration")
        self.assertEqual([r["detail"]["cause"] for r in rows], ["test", "test"])
        self.assertEqual(self.git("log", "-1", "--format=%s").strip(), "init")

    def test_a_lint_refusal_with_green_tests_is_not_an_attempt(self):
        self.write("src/app/tests/test_a.py", "# @ac(T-1:AC-01)\n" + PASS)
        self.write("src/app/a.py", "BAD\n")
        code, _, _ = self.commit("T-1", "--ac", "AC-01", "-m", "x", "--", "src/app/a.py")
        self.assertEqual(code, 1)
        self.assertEqual(self.counters()["ac_iterations"], {})
        self.assertEqual(self.counters()["commit_refusals"], {"AC-01": 1})
        failure = of_type(self.cfg, "gate_failure")[-1]["detail"]
        self.assertEqual((failure["cause"], failure["ac"]), ("lint", "AC-01"))

    def test_green_tests_and_checks_commit(self):
        self.write("src/app/tests/test_a.py", "# @ac(T-1:AC-01)\n" + PASS)
        code, out, err = self.commit("T-1", "--ac", "AC-01", "-m", "feat: AC-01", "--", "src/app/a.py")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.git("log", "-1", "--format=%s").strip(), "feat: AC-01")

    def test_an_ac_without_a_tagged_test_or_unknown_is_refused(self):
        self.assertEqual(self.commit("T-1", "--ac", "AC-01", "-m", "x", "--", "src/app/a.py")[0], 2)
        self.assertEqual(self.commit("T-1", "--ac", "AC-09", "-m", "x", "--", "src/app/a.py")[0], 2)
        self.assertEqual(self.counters()["ac_iterations"], {})

    def test_fixers_run_before_the_tests_only_with_ac(self):
        self.cfg.raw["gates"]["fix"] = ["python3 -c \"open('src/app/fixed.log','a').write('x')\""]
        self.write("src/app/tests/test_a.py", "# @ac(T-1:AC-01)\n" + PASS)
        self.commit("T-1", "-m", "no ac", "--", "src/app/a.py")
        self.assertFalse((self.root / "src/app/fixed.log").exists())
        self.write("src/app/a.py", "ok again\n")
        self.commit("T-1", "--ac", "AC-01", "-m", "x", "--", "src/app/a.py")
        self.assertTrue((self.root / "src/app/fixed.log").exists())


class Phases(RepoCase):
    def test_init_and_set_phase_keep_history_and_emit(self):
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])
        started = state.read(self.cfg, "T-1")["started_at"]
        state.set_phase(self.cfg, "T-1", "red")
        state.set_phase(self.cfg, "T-1", "red")  # unchanged: no record
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01", "AC-02"])  # a re-scope
        st = state.read(self.cfg, "T-1")
        self.assertEqual(st["started_at"], started)
        self.assertEqual([h["phase"] for h in st["phase_history"]], ["normalize", "red", "normalize"])
        moves = [(r["detail"]["from"], r["detail"]["to"]) for r in of_type(self.cfg, "phase")]
        self.assertEqual(moves, [(None, "normalize"), ("normalize", "red"), ("red", "normalize")])

    def test_phase_is_owned_and_records_carry_checkout_and_session(self):
        self.assertEqual(run(signalcmd.main, self.cfg, ["emit", "--type", "phase", "--ticket", "T-1"])[0], 2)
        rec = signals.emit(self.cfg, "gate_failure", "T-1", session_id="s-1")
        self.assertEqual((rec["checkout"], rec["session_id"]), (self.root.name, "s-1"))

    def test_summary_counts_minutes_per_phase(self):
        for at, to in (("2026-01-01T10:00:00+00:00", "normalize"), ("2026-01-01T10:30:00+00:00", "red"),
                       ("2026-01-01T10:45:00+00:00", "green")):
            signals.emit(self.cfg, "phase", "T-1", phase=to, detail={"to": to}, at=at)
        minutes = retro.summarize(signals.load(self.cfg))["phase_minutes"]
        self.assertEqual({k: v["minutes"] for k, v in minutes.items()}, {"normalize": 30.0, "red": 15.0})


class PausesAndFollowUps(RepoCase):
    def test_pause_needs_a_class_and_a_question(self):
        with self.assertRaises(signals.SignalError):
            signals.emit(self.cfg, "human_pause", "T-1", detail={"class": "whim", "question": "q"})
        with self.assertRaises(signals.SignalError):
            signals.emit(self.cfg, "human_pause", "T-1", detail={"class": "merge"})
        with self.assertRaises(signals.SignalError):
            signals.emit(self.cfg, "follow_up", "T-1", detail={"decision": "later"})

    def test_resolving_a_pause_records_when_it_was_answered(self):
        pid = signals.emit(self.cfg, "human_pause", "T-1", detail={"class": "ac_approval", "question": "ok?"})["id"]
        signals.emit(self.cfg, "human_pause", "T-1", detail={"class": "merge", "question": "merge?"})
        res = signals.resolve(self.cfg, pid, "approved")
        self.assertEqual(res["detail"]["answered_at"], res["at"])
        signals.emit(self.cfg, "follow_up", "T-1", detail={"decision": "new_ticket", "id": "FU-1"})
        summary = retro.summarize(signals.load(self.cfg))
        self.assertEqual(summary["human_pauses"]["ac_approval"]["open"], [])
        self.assertEqual(len(summary["human_pauses"]["ac_approval"]["wait_minutes"]), 1)
        self.assertEqual(len(summary["human_pauses"]["merge"]["open"]), 1)
        self.assertEqual(summary["follow_ups"]["new_ticket"]["count"], 1)


class VerdictSignals(RepoCase):
    def setUp(self):
        super().setUp()
        self.write("work/handoffs/core/T-1.md", "# T-1\n\n## Post-mortem\n")
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"], handoff="work/handoffs/core/T-1.md")
        verdict.RETRY_WINDOW, saved = 0.05, verdict.RETRY_WINDOW
        self.addCleanup(setattr, verdict, "RETRY_WINDOW", saved)

    def stop(self, text):
        entry = {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}
        self.write("t/agent-a1.jsonl", json.dumps(entry))
        self.write("t/agent-a1.meta.json", json.dumps({"agentType": "tdd-reviewer"}))
        payload = {"agent_id": "a1", "session_id": "s-9", "agent_transcript_path": str(self.root / "t/agent-a1.jsonl")}
        return verdict.hook(self.cfg, json.dumps(payload))

    def test_a_filed_verdict_is_counted_once(self):
        body = json.dumps({"verdict": "READY", "findings": []})
        self.assertEqual(self.stop(body), "filed")
        self.stop(body)
        rows = of_type(self.cfg, "agent_verdict")
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["detail"]["verdict"], rows[0]["phase"], rows[0]["session_id"]),
                         ("READY", "normalize", "s-9"))

    def test_blocked_is_a_verdict_not_a_noop(self):
        self.assertEqual(self.stop("BLOCKED — missing: [the sweep results]"), "blocked")
        self.assertEqual(of_type(self.cfg, "agent_verdict")[0]["detail"]["verdict"], "BLOCKED")
        self.assertEqual(of_type(self.cfg, "hook_noop"), [])


class Quiet(RepoCase):
    def test_keeps_the_exit_code_logs_everything_prints_causes_and_tail(self):
        script = "print('\\n'.join(f'line {i}' for i in range(200))); print('ERROR src/x.py - boom'); raise SystemExit(4)"
        code, out, _ = run(quiet.main, self.cfg, ["--name", "suite", "--", "python3", "-c", script])
        self.assertEqual(code, 4)
        self.assertIn("rc=4", out)
        self.assertIn("ERROR src/x.py - boom", out)
        self.assertNotIn("line 10\n", out)
        logs = list(runs.log_dir(self.cfg).glob("*-suite.log"))
        self.assertEqual(len(logs), 1)
        self.assertIn("line 10\n", logs[0].read_text())

    def test_green_prints_no_cause_lines_and_bad_command_is_127(self):
        code, out, _ = run(quiet.main, self.cfg, ["--", "python3", "-c", "print('Error: not a failure')"])
        self.assertEqual(code, 0)
        self.assertEqual(out.count("Error: not a failure"), 1)  # tail only
        self.assertEqual(run(quiet.main, self.cfg, ["--", "/no/such/tool"])[0], 127)
        self.assertEqual(run(quiet.main, self.cfg, ["--name", "x"])[0], 2)

    def test_project_cause_patterns(self):
        self.cfg.raw["quiet"] = {"cause_patterns": ["^OOPS"]}
        _, out, _ = run(quiet.main, self.cfg, ["--", "python3", "-c", "print('OOPS one'); print('x'*3); raise SystemExit(1)"])
        self.assertIn("OOPS one", out.split("--- tail ---")[0])


class ContextHook(RepoCase):
    HANDOFF = ("# T-1\n\n## Progress\n- long history\n\n## Current state\n- AC-01 green\n\n"
               "## Next steps\n- AC-02\n\n## Post-mortem\n")

    def transcript(self, tokens):
        entry = {"type": "assistant", "message": {"usage": {"input_tokens": tokens, "cache_read_input_tokens": 5}}}
        return str(self.write("t/main.jsonl", json.dumps(entry) + "\n"))

    def arm(self):
        self.write("work/handoffs/core/T-1.md", self.HANDOFF)
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"], handoff="work/handoffs/core/T-1.md")

    def test_pre_compact_records_and_warns_inside_g1(self):
        self.arm()
        state.set_phase(self.cfg, "T-1", "g1")
        _, _, err = run(context.pre_compact, self.cfg, {"trigger": "auto", "transcript_path": self.transcript(100)})
        rec = of_type(self.cfg, "compaction")[-1]
        self.assertEqual((rec["detail"]["tokens"], rec["detail"]["unsafe"], rec["phase"]), (105, True, "g1"))
        self.assertIn("inside G1", err)

    def test_unsafe_between_review_and_dispose(self):
        self.assertIsNone(context.unsafe_window({"phase": "close"}))
        self.assertTrue(context.unsafe_window({"review": {"outcome": "published"}}))
        self.assertIsNone(context.unsafe_window({"review": {"outcome": "published", "dispositions": []}}))

    def test_session_start_after_compact_reinjects_disk_state(self):
        self.arm()
        _, out, _ = run(context.session_start, self.cfg, {"source": "compact", "session_id": "s-2"})
        self.assertIn("Armed ticket T-1: phase normalize, status in_progress", out)
        self.assertIn("- AC-01 green", out)
        self.assertIn("- AC-02", out)
        self.assertNotIn("long history", out)
        self.assertEqual(of_type(self.cfg, "compaction_resumed")[-1]["session_id"], "s-2")
        self.assertEqual(run(context.session_start, self.cfg, {"source": "startup"})[1], "")

    def test_set_phase_records_the_context_size(self):
        self.arm()
        payload = {"tool_name": "Bash", "transcript_path": self.transcript(40),
                   "tool_input": {"command": "python3 .harness/bin/h state set-phase T-1 --phase red"}}
        state.set_phase(self.cfg, "T-1", "red")
        context.post_tool_use(self.cfg, payload)
        context.post_tool_use(self.cfg, {**payload, "tool_input": {"command": "git status"}})
        rows = of_type(self.cfg, "context_size")
        self.assertEqual([(r["detail"]["phase"], r["detail"]["tokens"]) for r in rows], [("red", 45)])

    def test_unarmed_compactions_stay_out_of_the_store(self):
        run(context.pre_compact, self.cfg, {"trigger": "manual"})
        run(context.session_start, self.cfg, {"source": "compact"})
        self.assertFalse(self.cfg.signals_store.exists())
        log = context.unarmed_log(self.cfg)
        self.assertEqual([r["type"] for r in signals.load(self.cfg, [log])], ["compaction", "compaction_resumed"])

    def test_hook_main_never_raises(self):
        with contextlib.chdir(self.root):
            self.assertEqual(context.hook_main(io.StringIO("garbage")), 0)
            self.assertEqual(context.hook_main(io.StringIO(json.dumps({"hook_event_name": "PreCompact"}))), 0)


class RenderContext(RepoCase):
    def test_hooks_and_autocompact_are_rendered(self):
        built = render.build(self.cfg)
        self.assertIn("context.py", json.dumps(built["hooks"]["PreCompact"]))
        self.assertEqual(built["hooks"]["SessionStart"][0]["matcher"], "compact")
        self.assertEqual(built["hooks"]["PostToolUse"][0]["matcher"], "Bash")
        self.assertEqual(built["env"], {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "50"})
        self.cfg.raw["context"] = {"autocompact_pct": 0}
        self.assertNotIn("env", render.build(self.cfg))
