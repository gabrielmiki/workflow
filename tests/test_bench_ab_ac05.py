"""WF-101 AC-05: the auth mode chooses the credential (security invariant).  @ac(WF-101:AC-05)

Entry points: the model trials' and the smoke trials' Harbor processes, every other subprocess
of the command, and the harness agent's execs in the container. Channels: Harbor's argv, every
file of the run folder, the command's stdout and stderr, the body gh read.
"""

import asyncio
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from bench_ab_support import (TOKENS, VARS, ab_mod, ctrl_c, env_records, harbor_calls, install_records,
                              run, the_run, tool_records, world, argv)
from bench_harness_support import STEPS, RecordingEnv, trial_mod
from bench_record_support import holding

AUTH_VAR = {"subscription": "CLAUDE_CODE_OAUTH_TOKEN", "api-key": "ANTHROPIC_API_KEY"}
CYCLE = "h cycle BENCH-1"
PAUSE = json.dumps({"type": "human_pause", "ticket": "BENCH-1", "id": "p1", "phase": "normalize",
                    "detail": {"class": "technical", "question": "Which colour?"}})


def rev_of(w, ref):
    from bench_ab_support import rev
    return rev(w.repo, ref)


def only(var):
    """The credential variables as a process holding only ``var`` (or none) sees them."""
    return {k: (TOKENS[k] if k == var else None) for k in VARS}


class CommandProcesses(unittest.TestCase):
    def check_mode(self, mode):
        ab_mod(self)
        w = world(self, tasks=("t1",))
        code, _, err = run(self, w, argv(w, "base", "head", "quick", "--auth", mode))
        self.assertEqual(code, 0, err)
        runs = [r for r in env_records(w) if r["kind"] == "run"]
        model = [r for r in runs if r["mode"] == "model"]
        smoke = [r for r in runs if r["mode"] != "model"]
        self.assertEqual((len(model), len(smoke)), (2, 4))
        for r in model:
            self.assertEqual(r["vars"], only(AUTH_VAR[mode]), r)
        for r in smoke:
            self.assertEqual(r["vars"], only(None), r)
        return w

    def test_subscription_gives_the_model_trials_the_oauth_token_only(self):
        """@ac(WF-101:AC-05)"""
        self.check_mode("subscription")

    def test_api_key_gives_the_model_trials_the_api_key_only(self):
        """@ac(WF-101:AC-05)"""
        self.check_mode("api-key")

    def test_every_other_subprocess_gets_no_credential(self):
        """@ac(WF-101:AC-05)  harbor --version, docker info, git, tar, install.py, gh."""
        ab_mod(self)
        w = world(self, tasks=("t1",))
        code, _, err = run(self, w, argv(w, "base", "head", "quick", "--pr", "7"))
        self.assertEqual(code, 0, err)
        version = [r for r in env_records(w) if r["kind"] == "version"]
        self.assertEqual(len(version), 1)
        tools = tool_records(w)
        seen = {r["tool"] for r in tools}
        self.assertTrue({"docker", "git", "tar", "gh"} <= seen, seen)
        harness_check = [r for r in tool_records(w, "git") if "HEAD:template/.harness/bin" in r["argv"]
                         and "--verify" not in r["argv"]]  # smoke's check, not the fake's lookup
        self.assertTrue(harness_check, "smoke's harness check ran git outside the given environment")
        installs = install_records(w)
        self.assertEqual(len(installs), 2, "one scratch install per ref")
        for r in version + tools:
            self.assertEqual(r["vars"], only(None), r)
        for r in installs:
            self.assertEqual(r, only(None))


class Channels(unittest.TestCase):
    def echoing(self, plan=None, extra=()):
        ab_mod(self)
        w = world(self, tasks=("t1",), plan=plan)
        w.environ["FAKE_HARBOR_ECHO"] = "1"
        code, out, err = run(self, w, argv(w, "base", "head", "quick", *extra))
        return w, code, out, err

    def assert_clean(self, w, out, err):
        for value in TOKENS.values():
            for call in harbor_calls(w):
                self.assertNotIn(value, " ".join(call))
            self.assertEqual(holding(the_run(self, w), value), [])
            self.assertNotIn(value, out)
            self.assertNotIn(value, err)
            if w.gh_body.is_file():
                self.assertNotIn(value, w.gh_body.read_text())

    def test_no_credential_on_any_channel_after_a_run(self):
        """@ac(WF-101:AC-05)"""
        w, code, out, err = self.echoing(plan={"t1:model": {"exception": "boom", "reward": 1.0}},
                                         extra=("--pr", "7"))
        self.assertEqual(code, 0, err)
        self.assertTrue(w.gh_body.is_file(), "gh was not called")
        echoed = list(the_run(self, w).rglob("echo.txt"))
        self.assertTrue(echoed, "the fake echoed nothing, so the check proves nothing")
        self.assert_clean(w, out, err)

    def test_a_trial_without_a_result_does_not_leak_harbors_stderr(self):
        """@ac(WF-101:AC-05)  The fake echoes into its stderr; a trial with no result.json is the
        path where Harbor's stderr reaches the command (smoke.run_trial's error)."""
        ab_mod(self)
        from bench_ab_support import rev
        w = world(self, tasks=("t1",))
        plan = {f"t1:model:{rev(w.repo, 'head')}": {"no_result": True}}
        (w.tmp / "logs" / "plan.json").write_text(json.dumps(plan))
        w.environ["FAKE_HARBOR_ECHO"] = "1"
        code, out, err = run(self, w, argv(w, "base", "head", "quick", "--pr", "7"))
        self.assertEqual(code, 0, err)
        self.assertTrue(w.gh_body.is_file(), "gh was not called")
        self.assertTrue(list(the_run(self, w).rglob("echo.txt")), "the fake echoed nothing")
        self.assert_clean(w, out, err)

    def test_no_credential_on_any_channel_after_an_api_key_run(self):
        """@ac(WF-101:AC-05)"""
        w, code, out, err = self.echoing(plan={"t1:model": {"exception": "boom", "reward": 1.0}},
                                         extra=("--auth", "api-key", "--pr", "7"))
        self.assertEqual(code, 0, err)
        self.assertTrue(list(the_run(self, w).rglob("echo.txt")))
        self.assert_clean(w, out, err)

    def test_an_exception_after_the_trials_still_scrubs_the_run_folder(self):
        """@ac(WF-101:AC-05)"""
        ab_mod(self)
        from bench import record
        w = world(self, tasks=("t1",))
        w.environ["FAKE_HARBOR_ECHO"] = "1"
        with mock.patch.object(record, "write", side_effect=RuntimeError("disk full")):
            with self.assertRaises(RuntimeError):
                run(self, w, argv(w))
        run_dir = the_run(self, w)
        self.assertTrue(list(run_dir.rglob("echo.txt")), "the fake echoed nothing")
        for value in TOKENS.values():
            self.assertEqual(holding(run_dir, value), [])

    def test_the_report_is_posted_only_after_the_scrub(self):
        """@ac(WF-101:AC-05)"""
        ab_mod(self)
        from bench import scrub
        w = world(self, tasks=("t1",))
        real, seen = scrub.scrub, []

        def spy(*args, **kwargs):
            seen.append(len(tool_records(w, "gh")))
            return real(*args, **kwargs)

        with mock.patch.object(scrub, "scrub", side_effect=spy):
            code, _, err = run(self, w, argv(w, "base", "head", "quick", "--pr", "7"))
        self.assertEqual(code, 0, err)
        self.assertTrue(seen)
        self.assertEqual(set(seen), {0}, "gh ran before a scrub")
        self.assertEqual(len(tool_records(w, "gh")), 1)

    def test_a_timed_out_trial_leaves_no_credential_and_no_process(self):
        """@ac(WF-101:AC-05)  Harbor ignores SIGTERM; its group is killed; a process that escaped
        the group (a container) writes the token later, into a folder that is gone. Such a trial
        has no result, so it is retried (WF-102): both attempts are checked."""
        import os
        import time
        ab_mod(self)
        from bench import smoke
        w = world(self, tasks=("t1",))
        pidfile = w.tmp / "logs" / "child.pid"
        plan = {"t1:model:" + rev_of(w, "base"): {"linger": {"pidfile": str(pidfile), "after": 6}}}
        (w.tmp / "logs" / "plan.json").write_text(json.dumps(plan))
        with mock.patch.object(smoke, "TRIAL_TIMEOUT", 3), mock.patch.object(smoke, "TERM_GRACE", 1, create=True):
            code, out, err = run(self, w, argv(w))
        self.assertEqual(code, 0, err)
        self.assertTrue(pidfile.is_file(), "the fake never lingered")
        children = [int(line) for line in pidfile.read_text().splitlines()]
        self.assertEqual(len(children), 2, "the trial was not retried once")
        for child in children:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                try:
                    os.kill(child, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.1)
            else:
                os.kill(child, 9)
                self.fail("Harbor's process group outlived the trial")
        time.sleep(7)  # past the second attempt's escaped writer (6 s)
        run_dir = the_run(self, w)
        self.assertEqual(list(run_dir.rglob("late.txt")), [])
        for value in TOKENS.values():
            self.assertEqual(holding(run_dir, value), [])

    def lingering(self, after=6, lock=False):
        w = world(self, tasks=("t1",))
        pidfile = w.tmp / "logs" / "child.pid"
        knob = {"pidfile": str(pidfile), "after": after, "lock": lock}
        (w.tmp / "logs" / "plan.json").write_text(json.dumps({"t1:model:" + rev_of(w, "base"): {"linger": knob}}))
        return w, pidfile

    def assert_group_dead(self, pidfile):
        import os
        import time
        self.assertTrue(pidfile.is_file(), "the fake never lingered")
        child = int(pidfile.read_text())
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                return
            time.sleep(0.1)
        os.kill(child, 9)
        self.fail("Harbor's process group outlived the trial")

    def test_an_interrupt_during_a_trial_stops_harbor_and_leaves_no_credential(self):
        """@ac(WF-101:AC-05)  Ctrl-C reaches only the command (Harbor has its own process group):
        the trial is stopped and its folder removed as on a timeout."""
        import threading
        import time
        ab_mod(self)
        from bench import smoke
        w, pidfile = self.lingering()
        start = time.monotonic()
        press = ctrl_c(self)

        def interrupt():  # once the fake is lingering, as a person pressing Ctrl-C
            deadline = time.monotonic() + 30
            while not pidfile.is_file() and time.monotonic() < deadline:
                time.sleep(0.05)
            press()

        threading.Thread(target=interrupt, daemon=True).start()
        with mock.patch.object(smoke, "TERM_GRACE", 1):
            with self.assertRaises(KeyboardInterrupt):
                run(self, w, argv(w))
        self.assert_group_dead(pidfile)
        time.sleep(max(0.0, start + 9 - time.monotonic()))  # past the escaped writer's 6 s
        run_dir = the_run(self, w)
        trial_jobs = run_dir / "jobs" / "01-a-t1-r1"  # what Harbor made inside it is gone
        self.assertEqual(list(trial_jobs.iterdir()) if trial_jobs.exists() else [], [])
        for value in TOKENS.values():
            self.assertEqual(holding(run_dir, value), [])

    def test_a_trial_folder_that_cannot_be_removed_is_named_loudly(self):
        """@ac(WF-101:AC-05)  A removal that fails is never silent."""
        import os
        ab_mod(self)
        from bench import smoke
        w, pidfile = self.lingering(after=60, lock=True)

        def unlock():
            for top, dirs, _ in os.walk(w.tmp):
                for d in dirs:
                    try:
                        os.chmod(os.path.join(top, d), 0o755)
                    except OSError:
                        pass
        self.addCleanup(unlock)
        with mock.patch.object(smoke, "TRIAL_TIMEOUT", 3), mock.patch.object(smoke, "TERM_GRACE", 1):
            with self.assertRaises(Exception) as ctx:
                run(self, w, argv(w))
        chain, e = [], ctx.exception
        while e is not None:
            chain.append(str(e))
            e = e.__context__
        self.assertTrue(any("could not be removed" in s and "01-a-t1-r1" in s for s in chain), chain)
        self.assert_group_dead(pidfile)

    def test_no_credential_in_the_run_folder_after_a_fingerprint_mismatch(self):
        """@ac(WF-101:AC-05)"""
        ab_mod(self)
        from bench_ab_support import rev, make_repo  # noqa: F401
        w = world(self, tasks=("t1",))
        head = rev(w.repo, "head")
        plan = {f"t1:model:{head}": {"reward": 1.0, "model": "another-model"}}
        (w.tmp / "logs" / "plan.json").write_text(json.dumps(plan))
        w.environ["FAKE_HARBOR_ECHO"] = "1"
        code, out, err = run(self, w, argv(w))
        self.assertEqual(code, 2, err)
        self.assertTrue(list(the_run(self, w).rglob("echo.txt")))
        self.assert_clean(w, out, err)


def model_run(case, auth, environ):
    """``harness_trial.run`` in model mode against a recording env whose store holds one
    unscripted question (so the persona and a resume run); returns ``(env, error)``."""
    mod = trial_mod(case)
    import tempfile
    from bench_harness_support import INSTRUCTION, TASK
    env = RecordingEnv([("signals.jsonl", 0, PAUSE + "\n"), ("--no-session-persistence", 0, "blue")])
    logs = tempfile.TemporaryDirectory(prefix="wf101-logs-")
    case.addCleanup(logs.cleanup)
    kwargs = {} if auth is None else {"auth": auth, "environ": environ}
    import inspect
    if kwargs and not {"auth", "environ"} <= set(inspect.signature(mod.run).parameters):
        case.fail("harness_trial.run takes no auth/environ keywords")
    try:
        asyncio.run(mod.run(env, INSTRUCTION, ref="HEAD", task_dir=TASK, mode="model",
                            model="claude-sonnet-5-5", logs_dir=Path(logs.name), **kwargs))
    except TypeError:
        raise
    except Exception as e:
        return env, e
    return env, None


def kinds(env):
    """``{name: [exec env, …]}`` for the setup steps, the cycle, the resumes and the persona."""
    out = {"setup": [], "cycle": [], "resume": [], "persona": [], "other": []}
    for _, command, _, run_env in env.execs():
        if any(STEPS[s] in command for s in ("start", "install", "render", "commit-install", "ticket")):
            out["setup"].append(run_env)
        elif CYCLE in command:
            out["cycle"].append(run_env)
        elif "--continue" in command:
            out["resume"].append(run_env)
        elif "--no-session-persistence" in command:
            out["persona"].append(run_env)
        else:
            out["other"].append(run_env)
    return out


class AgentExecs(unittest.TestCase):
    def check(self, auth):
        var = AUTH_VAR[auth]
        env, err = model_run(self, auth, dict(TOKENS))
        self.assertIsNone(err)
        k = kinds(env)
        self.assertTrue(k["setup"] and k["cycle"] and k["resume"] and k["persona"], {n: len(v) for n, v in k.items()})
        for name in ("cycle", "resume", "persona"):
            for e in k[name]:
                self.assertEqual(e.get(var), TOKENS[var], name)
                self.assertEqual([v for v in VARS if v != var and v in e], [], name)
        for e in k["setup"] + k["other"]:
            self.assertEqual([v for v in VARS if v in e], [])

    def test_subscription_reaches_the_cycle_resume_and_persona_only(self):
        """@ac(WF-101:AC-05)"""
        self.check("subscription")

    def test_api_key_reaches_the_cycle_resume_and_persona_only(self):
        """@ac(WF-101:AC-05)"""
        self.check("api-key")

    def test_no_auth_mode_forwards_no_credential(self):
        """@ac(WF-101:AC-05)"""
        with mock.patch.dict("os.environ", TOKENS):
            env, err = model_run(self, None, None)
        self.assertIsNone(err)
        k = kinds(env)
        for e in sum(k.values(), []):
            self.assertEqual([v for v in VARS if v in e], [])
        self.assertEqual(set(k["cycle"][0]), {"ANTHROPIC_MODEL", "PERMISSION_MODE", "CYCLE_TIMEOUT"})

    def test_a_missing_token_is_refused_before_anything_runs(self):
        """@ac(WF-101:AC-05)"""
        env, err = model_run(self, "subscription", {"ANTHROPIC_API_KEY": TOKENS["ANTHROPIC_API_KEY"]})
        self.assertIsInstance(err, trial_mod(self).StepError)
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN", str(err))
        self.assertEqual(env.execs(), [])


class HarnessAgentPassThrough(unittest.TestCase):
    def test_the_agent_passes_the_auth_mode_and_the_process_environment(self):
        """@ac(WF-101:AC-05)"""
        base = types.ModuleType("harbor.agents.base")

        class BaseAgent:
            def __init__(self, logs_dir=None, model_name=None, **kwargs):
                self.logs_dir, self.model_name = logs_dir, model_name

        base.BaseAgent = BaseAgent
        stubs = {"harbor": types.ModuleType("harbor"), "harbor.agents": types.ModuleType("harbor.agents"),
                 "harbor.agents.base": base}
        import bench.harness_trial  # noqa: F401  (imported outside the patch: one copy for every test)
        sys.modules.pop("bench.harbor_agents.harness", None)
        with mock.patch.dict(sys.modules, stubs):
            import importlib
            agent_mod = importlib.import_module("bench.harbor_agents.harness")
            calls = []

            async def fake_run(*args, **kwargs):
                calls.append(kwargs)

            with mock.patch.object(agent_mod.harness_trial, "run", fake_run), \
                    mock.patch.dict("os.environ", TOKENS):
                agent = agent_mod.HarnessAgent(Path("/tmp/logs"), "m", task_dir="/tmp/t", ref="x",
                                               mode="model", auth="subscription")
                asyncio.run(agent.run("do it", object(), None))
                import os
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0].get("auth"), "subscription")
                passed = calls[0].get("environ")
                self.assertIsNotNone(passed)
                self.assertEqual(passed.get("CLAUDE_CODE_OAUTH_TOKEN"), os.environ["CLAUDE_CODE_OAUTH_TOKEN"])
        sys.modules.pop("bench.harbor_agents.harness", None)


if __name__ == "__main__":
    unittest.main()
