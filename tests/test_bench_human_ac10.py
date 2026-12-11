"""WF-99 AC-10: model mode runs the human after the cycle, with hooks on and the intent hidden.
@ac(WF-99:AC-10)"""

import importlib
import json
import shlex
import tomllib
import types
import unittest

from bench_harness_support import TASK, RecordingEnv, harness_json, run_steps, trial_mod
from bench_human_support import HOSTILE

MODEL = "claude-sonnet-5-5"
QUESTION = 'q "x" $(touch y)\nz'
PAUSE = {"at": "2026-12-11T00:00:00+00:00", "id": "p0000000001", "type": "human_pause", "ticket": "BENCH-1",
         "phase": "green", "detail": {"class": "technical", "question": QUESTION}}


class TrialEnv(RecordingEnv):
    """The recording env, with a run that stopped at one open unscripted pause and reaches
    in_review once resumed; the persona answers ``the answer``."""

    def __init__(self):
        super().__init__([("--no-session-persistence", 0, "the answer\n")])  # the wrapper strips stdout
        self.resumed = False

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        self.timeouts = getattr(self, "timeouts", {})
        for marker in ("--continue", "--no-session-persistence"):
            if marker in command:
                self.timeouts[marker] = timeout_sec
        if "--continue" in command:
            self.resumed = True
        if "state show" in command:
            self.calls.append(("exec", command, cwd, dict(env or {})))
            status = "in_review" if self.resumed else "in_progress"
            return types.SimpleNamespace(return_code=0, stdout=json.dumps({"status": status}), stderr="")
        if "signals.jsonl" in command:
            self.calls.append(("exec", command, cwd, dict(env or {})))
            return types.SimpleNamespace(return_code=0, stdout=json.dumps(PAUSE) + "\n", stderr="")
        return await super().exec(command, cwd=cwd, env=env, timeout_sec=timeout_sec, user=user)


def intent(case):
    path = TASK / "human.toml"
    case.assertTrue(path.is_file(), f"{path} does not exist")
    return tomllib.loads(path.read_text())["intent"]


class ModelModeWiring(unittest.TestCase):
    def setUp(self):
        self.env = TrialEnv()
        self.logs, err = run_steps(self, self.env, mode="model", model=MODEL)
        self.assertIsNone(err)

    def _one(self, marker):
        found = [c for c in self.env.execs() if marker in c[1]]
        self.assertEqual(len(found), 1, f"execs holding {marker!r}: {found}")
        return found[0]

    def test_the_human_runs_after_the_cycle_and_its_result_is_recorded(self):
        """@ac(WF-99:AC-10)"""
        commands = [c[1] for c in self.env.execs()]
        cycle = commands.index("python3 .harness/bin/h cycle BENCH-1")
        self.assertTrue(any("--continue" in c for c in commands[cycle + 1:]))
        human = harness_json(self.logs)["human"]
        self.assertEqual((human["completed"], human["reason"], human["rounds"], human["persona"],
                          human["scripted"]), (True, None, 1, 1, 0))
        self.assertEqual([(a["pause"], a["by"], a["answer"]) for a in human["answers"]],
                         [("p0000000001", "persona", "the answer")])

    def test_the_resume_keeps_the_hooks_and_the_model(self):
        """@ac(WF-99:AC-10)"""
        _, command, cwd, run_env = self._one("--continue")
        argv = shlex.split(command)
        self.assertEqual(cwd, "/app")
        self.assertEqual(argv[:2], ["claude", "-p"])
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "acceptEdits")
        self.assertEqual(argv[argv.index("--settings") + 1], "/app/.claude/settings.json")
        self.assertEqual(argv[argv.index("--max-turns") + 1], "250")  # the cycle's turn cap
        self.assertEqual(argv[-2], "--continue")
        self.assertIn("p0000000001", argv[-1])
        self.assertEqual(run_env.get("ANTHROPIC_MODEL"), MODEL)
        mod = trial_mod(self)
        self.assertEqual(shlex.split(mod.resume_command(HOSTILE))[-2:], ["--continue", HOSTILE])

    def test_the_persona_runs_outside_the_project_with_no_tools(self):
        """@ac(WF-99:AC-10)"""
        _, command, cwd, _ = self._one("--no-session-persistence")
        argv = shlex.split(command)
        self.assertEqual(cwd, "/tmp")
        self.assertEqual(argv[:2], ["claude", "-p"])
        self.assertEqual(argv[argv.index("--model") + 1], "claude-haiku-5-5")
        self.assertEqual(argv[argv.index("--tools") + 1], "")
        self.assertIn(intent(self), argv[argv.index("--system-prompt") + 1])
        self.assertEqual(argv[-1], QUESTION)
        mod = trial_mod(self)
        self.assertEqual(shlex.split(mod.persona_command(HOSTILE, "i"))[-1], HOSTILE)

    def test_the_intent_never_reaches_the_project(self):
        """@ac(WF-99:AC-10)"""
        secret = intent(self)
        script_bytes = (TASK / "human.toml").read_bytes()
        for kind, dst, content in self.env.uploads():
            blobs = content.values() if kind == "upload_dir" else [content]
            for blob in blobs:
                self.assertNotEqual(blob, script_bytes, dst)
                self.assertNotIn(secret.encode(), blob, dst)
        exported = [name for kind, dst, content in self.env.uploads() if kind == "upload_dir"
                    and dst == "/opt/harness-src" for name in content]
        self.assertTrue(exported)
        self.assertFalse([n for n in exported if n.startswith("bench/")], "the benchmark reached the container")
        for _, command, cwd, run_env in self.env.execs():
            if cwd != "/tmp":  # /app, or Harbor's default workdir, which is /app
                self.assertNotIn(secret, command)
                self.assertNotIn(secret, " ".join(run_env.values()))

    def test_no_command_skips_the_hooks(self):
        """@ac(WF-99:AC-10)"""
        self._one("--continue")  # the resume ran, so its command is among those checked
        self._one("--no-session-persistence")
        for _, command, _, run_env in self.env.execs():
            self.assertNotIn("bypassPermissions", command)
            self.assertNotIn("bypassPermissions", " ".join(run_env.values()))

    def test_the_persona_and_the_resume_have_deadlines(self):
        """@ac(WF-99:AC-10) Review F-02: a stalled model call cannot eat the trial's budget."""
        mod = trial_mod(self)
        self.assertEqual(self.env.timeouts["--no-session-persistence"], mod.PERSONA_TIMEOUT)
        self.assertEqual(self.env.timeouts["--continue"], mod.RESUME_TIMEOUT)
        self.assertTrue(0 < mod.PERSONA_TIMEOUT <= 600)
        self.assertTrue(0 < mod.RESUME_TIMEOUT <= 5400)  # h cycle's own default timeout


class PersonaCommandFails(unittest.TestCase):
    def test_a_failing_persona_command_ends_the_trial_as_a_persona_error(self):
        """@ac(WF-99:AC-10)"""
        env = TrialEnv()
        env.script = [("--no-session-persistence", 1, "")]
        logs, err = run_steps(self, env, mode="model", model=MODEL)
        self.assertIsNone(err)
        human = harness_json(logs)["human"]
        self.assertFalse(human["completed"])
        self.assertTrue(human["reason"].startswith("persona error: exit 1"), human["reason"])
        self.assertFalse(any("--continue" in c[1] for c in env.execs()))


if __name__ == "__main__":
    unittest.main()
