"""WF-126 AC-04: the credential stays out of the new channels (security invariant)."""

import json
import os
import re
import subprocess
import unittest

from bench_real_support import (AUTH_VAR, CRED_VARS, TASK, TOKENS, Ctx, UsageEnv, assistant, doc,
                                harness_json, image, model_trial, require_docker, text, trial_mod)

VALUES = tuple(TOKENS.values())
ECHO = text(assistant("m1", input=10, output=5, text=" ".join(VALUES)),
            assistant("m2", VALUES[0], input=1, output=1),
            assistant("m3", f"claude-{VALUES[1]}", input=1, output=1))


def leaks(blob):
    return [v for v in VALUES if v in blob]


class UsageChannels(unittest.TestCase):
    def trial(self, mode, usage):
        env, ctx = UsageEnv(usage), Ctx()
        logs, err = model_trial(self, env, ctx, auth=mode, environ=dict(TOKENS))
        return env, ctx, logs, err

    def check_clean(self, logs, ctx):
        self.assertEqual(leaks((logs / "harness.json").read_text()), [])
        self.assertEqual(leaks(repr(ctx.values())), [])

    def test_the_usage_exec_gets_no_credential_in_either_mode(self):
        """@ac(WF-126:AC-04)"""
        for mode in AUTH_VAR:
            env, _, _, err = self.trial(mode, ("out", doc(ECHO)))
            self.assertIsNone(err, mode)
            execs = env.usage_execs()
            self.assertEqual(len(execs), 1, mode)
            command, _, run_env, _ = execs[0]
            self.assertIsNone(run_env, mode)
            self.assertEqual(leaks(command), [], mode)

    def test_transcripts_echoing_the_values_leave_harness_json_and_the_context_clean(self):
        """@ac(WF-126:AC-04)"""
        for mode in AUTH_VAR:
            _, ctx, logs, err = self.trial(mode, ("out", doc(ECHO)))
            self.assertIsNone(err, mode)
            usage = harness_json(logs)["usage"]
            self.assertEqual(usage["n_input_tokens"], 12, mode)  # the odd names still count, as `other`
            self.check_clean(logs, ctx)

    def test_a_value_used_as_a_file_or_model_name_is_not_recorded(self):
        """@ac(WF-126:AC-04)"""
        value = "claude-" + "k" * 20  # shaped like a model name, so only the redaction stops it
        out = doc(text(assistant("m1", value, input=1, output=1)), skipped=[(f"{value}.jsonl", "a link")])
        for mode, var in AUTH_VAR.items():
            env, ctx = UsageEnv(("out", out)), Ctx()
            logs, err = model_trial(self, env, ctx, auth=mode, environ={var: value})
            self.assertIsNone(err, mode)
            body = (logs / "harness.json").read_text()
            self.assertIn("skipped_files", body)
            self.assertNotIn(value, body, mode)

    def test_the_credential_the_run_does_not_use_is_redacted_too(self):
        """@ac(WF-126:AC-04)"""
        for mode, var in AUTH_VAR.items():
            for value in VALUES:
                with self.subTest(mode=mode, own=value == TOKENS[var]):
                    out = doc(ECHO, skipped=[(f"{value}.jsonl", "a link")])
                    _, ctx, logs, err = self.trial(mode, ("out", out))
                    self.assertIsNone(err)
                    self.assertEqual(len(harness_json(logs)["usage"]["skipped_files"]), 1)
                    self.check_clean(logs, ctx)

    def test_a_credential_too_short_to_redact_stops_the_trial_before_it_starts(self):
        """@ac(WF-126:AC-04)"""
        env = UsageEnv()
        _, err = model_trial(self, env, Ctx(), auth="subscription",
                             environ={**TOKENS, "ANTHROPIC_API_KEY": "short"})
        self.assertIsInstance(err, trial_mod(self).StepError)
        self.assertEqual(env.raw, [])

    def test_a_failing_usage_exec_leaks_nothing_through_its_error(self):
        """@ac(WF-126:AC-04)"""
        echo = " ".join(VALUES)
        for mode in AUTH_VAR:
            for usage in (("rc", 1, f"stderr {echo}"), ("raise", RuntimeError(f"lost {echo}"))):
                _, ctx, logs, err = self.trial(mode, usage)
                self.assertIsNone(err, (mode, usage[0]))
                self.assertEqual(leaks(harness_json(logs)["usage"]["error"]), [])
                self.check_clean(logs, ctx)

    def test_the_cycle_resume_and_persona_keep_the_mode_credential_off_command_lines(self):
        """@ac(WF-126:AC-04)"""
        for mode, var in AUTH_VAR.items():
            env, _, _, err = self.trial(mode, ("out", doc(ECHO)))
            self.assertIsNone(err)
            for marker in ("h cycle BENCH-1", "--continue", "--no-session-persistence"):
                self.assertIsNotNone(env.index(marker), f"{marker}: no such exec ran")
            for command, _, run_env, _ in env.raw:
                self.assertEqual(leaks(command), [], command[:80])
                if any(m in command for m in ("h cycle BENCH-1", "--continue", "--no-session-persistence")):
                    self.assertEqual((run_env or {}).get(var), TOKENS[var], command[:60])
                    other = [v for v in CRED_VARS if v != var and v in (run_env or {})]
                    self.assertEqual(other, [], command[:60])
                elif ".claude/projects" in command:
                    self.assertTrue(run_env is None or not set(run_env) & set(CRED_VARS))


class ImageChannels(unittest.TestCase):
    def test_the_dockerfile_names_no_credential(self):
        """@ac(WF-126:AC-04)"""
        body = (TASK / "environment" / "Dockerfile").read_text()
        for var in CRED_VARS + ("ANTHROPIC_AUTH_TOKEN",):
            self.assertIsNone(re.search(rf"^\s*(ARG|ENV)\b.*\b{var}\b", body, re.M | re.I), var)
        self.assertFalse(list(TASK.glob("**/*compose*.y*ml")), "a compose file would open a build-arg route")

    def test_check_installs_docker_build_gets_no_credential(self):
        """@ac(WF-126:AC-04)"""
        from bench_ab_support import rev, tool_records, world
        mod = trial_mod(self)
        w = world(self, tasks=("t1",))
        try:
            mod.check_install(rev(w.repo, "base"), root=w.repo, config=w.suite / "t1" / "harness.toml",
                              image_dir=w.suite / "t1" / "environment", ref="base", docker=str(w.docker),
                              env=dict(os.environ, **TOKENS))
        except mod.StepError:
            pass  # the fake run may refuse; only the build's environment matters here
        builds = [r for r in tool_records(w, "docker") if r["argv"][:1] == ["build"]]
        self.assertTrue(builds, "check_install ran no docker build")
        for r in builds:
            self.assertEqual([k for k, v in r["vars"].items() if v], [])
            self.assertEqual(leaks(json.dumps(r["argv"])), [])

    def test_a_real_build_bakes_no_credential_into_the_image(self):
        """@ac(WF-126:AC-04)"""
        require_docker(self)
        img = image(self, env=dict(os.environ, **TOKENS))
        history = subprocess.run(["docker", "history", "--no-trunc", img], capture_output=True, text=True, timeout=60)
        inspect = subprocess.run(["docker", "image", "inspect", img], capture_output=True, text=True, timeout=60)
        self.assertEqual(history.returncode, 0, history.stderr)
        self.assertEqual(leaks(history.stdout + inspect.stdout), [])


if __name__ == "__main__":
    unittest.main()
