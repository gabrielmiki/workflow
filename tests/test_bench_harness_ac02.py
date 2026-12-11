"""WF-98 AC-02: the cycle runs with the pinned model and hooks on.  @ac(WF-98:AC-02)"""

import unittest

from bench_harness_support import RecordingEnv, harness_json, run_steps

MODEL = "claude-sonnet-5-5"
CYCLE = "python3 .harness/bin/h cycle BENCH-1"


class CycleInvocation(unittest.TestCase):
    def test_model_mode_runs_the_cycle_with_the_model_and_accept_edits(self):
        """@ac(WF-98:AC-02)"""
        env = RecordingEnv()
        logs, err = run_steps(self, env, mode="model", model=MODEL)
        self.assertIsNone(err)
        # The simulated human runs after the cycle (WF-99), so the cycle is found by command.
        cycles = [c for c in env.execs() if c[1] == CYCLE]
        self.assertEqual(len(cycles), 1)
        _, command, cwd, run_env = cycles[0]
        self.assertEqual(cwd, "/app")
        self.assertEqual(run_env.get("ANTHROPIC_MODEL"), MODEL)
        self.assertEqual(run_env.get("PERMISSION_MODE"), "acceptEdits")
        for _, command, _, run_env in env.execs():
            self.assertNotIn("bypassPermissions", command)
            self.assertNotIn("bypassPermissions", " ".join(run_env.values()))
        # The harness source itself names the mode it refuses (cycle.py), so only what the
        # benchmark adds is searched: the config, the reviewer, the ticket.
        added = [c for c in env.uploads() if not c[1].startswith("/opt/harness-src")]
        self.assertTrue(added, "nothing besides the harness was uploaded")
        for kind, dst, content in added:
            blobs = content.values() if kind == "upload_dir" else [content]
            for blob in blobs:
                self.assertNotIn(b"bypassPermissions", blob, dst)
        record = harness_json(logs)
        self.assertEqual((record["mode"], record["preflight_exit"], record["cycle_exit"]), ("model", None, 0))

    def test_model_mode_without_a_model_is_refused_before_anything_runs(self):
        """@ac(WF-98:AC-02)"""
        for model in (None, ""):
            with self.subTest(model=model):
                env = RecordingEnv()
                _, err = run_steps(self, env, mode="model", model=model)
                self.assertIsNotNone(err)
                self.assertIn("needs a model", str(err))
                self.assertEqual(env.calls, [])

    def test_an_unknown_mode_is_refused_before_anything_runs(self):
        """@ac(WF-98:AC-02) Only model and no-model exist: a typo never falls into no-model."""
        env = RecordingEnv()
        _, err = run_steps(self, env, mode="bogus", model=MODEL)
        self.assertIsNotNone(err)
        self.assertIn("'bogus'", str(err))
        self.assertEqual(env.calls, [])

    def test_a_cycle_that_stops_short_is_recorded_not_raised(self):
        """@ac(WF-98:AC-02)"""
        env = RecordingEnv([("h cycle BENCH-1", 3, "")])
        logs, err = run_steps(self, env, mode="model", model=MODEL)
        self.assertIsNone(err)
        record = harness_json(logs)
        self.assertEqual((record["mode"], record["cycle_exit"]), ("model", 3))


if __name__ == "__main__":
    unittest.main()
