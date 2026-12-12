"""WF-126 AC-03: the trial hands its usage to Harbor."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from bench_real_support import (CYCLE, INSTRUCTION, TASK, Ctx, UsageEnv, assistant, doc, harness_json,
                                image, logs_dir, model_trial, require_docker, text, trial_kwargs,
                                trial_mod, usage_mod)

MAIN = text(assistant("m1", input=10, cache_write=100, split=(0, 100), cache_read=1000, output=50))
SUB = text(assistant("h1", "claude-haiku-5-5", input=5, cache_read=200, output=9))


class HandOff(unittest.TestCase):
    def expected(self):
        return usage_mod(self).summarize([MAIN, SUB])

    def check_filled(self, logs, ctx):
        want = self.expected()
        usage = (harness_json(logs) or {}).get("usage")
        self.assertIsNotNone(usage, "harness.json holds no usage")
        for k in ("n_input_tokens", "n_cache_tokens", "n_output_tokens"):
            self.assertEqual(usage[k], want[k], k)
            self.assertEqual(getattr(ctx, k), want[k], k)
        self.assertAlmostEqual(usage["cost_usd"], want["cost_usd"], places=9)
        self.assertAlmostEqual(ctx.cost_usd, want["cost_usd"], places=9)
        self.assertEqual(usage["models"], json.loads(json.dumps(want["models"])))

    def test_a_normal_end_records_the_usage_and_fills_the_context(self):
        """@ac(WF-126:AC-03)"""
        env, ctx = UsageEnv(("out", doc(MAIN, SUB))), Ctx()
        logs, err = model_trial(self, env, ctx)
        self.assertIsNone(err)
        self.check_filled(logs, ctx)

    def test_a_cycle_exiting_non_zero_still_hands_the_usage_over(self):
        """@ac(WF-126:AC-03)"""
        env, ctx = UsageEnv(("out", doc(MAIN, SUB)), script=[(CYCLE, 3, "")]), Ctx()
        logs, err = model_trial(self, env, ctx)
        self.assertIsNone(err)
        self.assertEqual(harness_json(logs)["cycle_exit"], 3)
        self.check_filled(logs, ctx)

    def test_a_raising_human_reads_the_usage_after_the_store_then_propagates(self):
        """@ac(WF-126:AC-03)"""
        mod = trial_mod(self)
        env, ctx = UsageEnv(("out", doc(MAIN, SUB))), Ctx()

        async def boom(*a, **k):
            raise RuntimeError("the simulated human broke")

        with mock.patch.object(mod.simulated_human, "drive", boom):
            logs, err = model_trial(self, env, ctx)
        self.assertIsInstance(err, RuntimeError)
        self.assertIn("simulated human broke", str(err))
        store, usage = env.index("signals.jsonl"), env.index(".claude/projects")
        self.assertIsNotNone(usage, "no usage exec ran")
        self.assertIsNotNone(store)
        self.assertLess(store, usage, "the usage was read before the signal store was copied")
        self.check_filled(logs, ctx)

    def test_a_trial_cancelled_during_a_resume_still_hands_the_usage_over(self):
        """@ac(WF-126:AC-03)"""
        self.check_cancelled(UsageEnv(("out", doc(MAIN, SUB)), block_resume=True))

    def test_a_trial_cancelled_during_the_cycle_still_hands_the_usage_over(self):
        """@ac(WF-126:AC-03)"""
        env = UsageEnv(("out", doc(MAIN, SUB)), block_cycle=True)
        self.check_cancelled(env)
        self.assertIsNone(env.index("--continue"))

    def check_cancelled(self, env):
        mod, ctx = trial_mod(self), Ctx()
        logs = logs_dir(self)
        kwargs = trial_kwargs(self, mod, ctx, None, None)

        async def go():
            task = asyncio.create_task(mod.run(env, INSTRUCTION, ref="HEAD", task_dir=TASK, mode="model",
                                               model="claude-sonnet-5-5", logs_dir=logs, **kwargs))
            await asyncio.wait_for(env.blocked.wait(), 60)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        asyncio.run(go())
        self.assertTrue(env.usage_execs(), "no usage exec after the cancellation")
        self.check_filled(logs, ctx)

    def test_harness_json_carries_skipped_files_the_line_count_and_the_price_date(self):
        """@ac(WF-126:AC-03)"""
        usage_mod(self)
        from bench import usage as usage_module
        out = doc(MAIN + "not json\n", skipped=[("big.jsonl", "over the per-file cap")])
        logs, err = model_trial(self, UsageEnv(("out", out)), Ctx())
        self.assertIsNone(err)
        usage = harness_json(logs)["usage"]
        self.assertEqual(usage["skipped_files"], [{"path": "big.jsonl", "why": "over the per-file cap"}])
        self.assertEqual(usage["skipped"], 1)
        self.assertEqual(usage["prices_as_of"], usage_module.PRICES_AS_OF)

    def test_the_usage_exec_is_bounded_and_runs_outside_the_project(self):
        """@ac(WF-126:AC-03)"""
        mod = trial_mod(self)
        env = UsageEnv(("out", doc(MAIN)))
        model_trial(self, env, Ctx())
        execs = env.usage_execs()
        self.assertEqual(len(execs), 1)
        (command, cwd, run_env, timeout), = execs
        self.assertEqual(timeout, mod.USAGE_TIMEOUT)
        self.assertEqual(command, mod.usage_command())
        self.assertEqual(cwd, "/tmp")

    def test_without_a_context_the_usage_is_still_recorded(self):
        """@ac(WF-126:AC-03)"""
        logs, err = model_trial(self, UsageEnv(("out", doc(MAIN, SUB))), None)
        self.assertIsNone(err)
        self.assertEqual(harness_json(logs)["usage"]["n_output_tokens"], self.expected()["n_output_tokens"])

    def check_missing(self, usage_answer, constant):
        mod = trial_mod(self)
        env, ctx = UsageEnv(usage_answer), Ctx()
        logs, err = model_trial(self, env, ctx)
        self.assertIsNone(err, "a failed usage read failed the trial")
        self.assertEqual(ctx.values(), dict.fromkeys(Ctx.FIELDS))
        usage = harness_json(logs)["usage"]
        self.assertEqual(usage["error"], getattr(mod, constant))
        for k in ("cost_usd", "n_input_tokens", "n_cache_tokens", "n_output_tokens"):
            self.assertIsNone(usage[k])

    def test_a_usage_exec_timing_out_leaves_the_usage_missing(self):
        """@ac(WF-126:AC-03)"""
        self.check_missing(("raise", TimeoutError()), "USAGE_TIMED_OUT")
        # Harbor 0.28.0's own exec timeout (evidence/WF-126/harbor-exec-timeout.txt)
        self.check_missing(("raise", RuntimeError("Command timed out after 120 seconds")), "USAGE_TIMED_OUT")

    def test_a_lost_container_leaves_the_usage_missing(self):
        """@ac(WF-126:AC-03)"""
        self.check_missing(("raise", RuntimeError("container not found")), "USAGE_LOST")

    def test_a_usage_exec_exiting_non_zero_leaves_the_usage_missing(self):
        """@ac(WF-126:AC-03)"""
        self.check_missing(("rc", 1, "python3: boom"), "USAGE_FAILED")

    def test_unreadable_usage_output_is_a_failed_read(self):
        """@ac(WF-126:AC-03)"""
        whole = doc(MAIN)
        for out in ("", whole[:-5], "[]", '{"files": [{"path": "a", "text": 1}], "skipped_files": []}'):
            with self.subTest(out=out[:40]):
                self.check_missing(("out", out), "USAGE_FAILED")

    def test_an_oversized_usage_output_is_a_failed_read(self):
        """@ac(WF-126:AC-03)"""
        usage, whole = usage_mod(self), doc(MAIN)
        self.assertGreaterEqual(getattr(usage, "OUTPUT", 0), usage.TOTAL)  # the reader's own cap fits
        with mock.patch.object(usage, "OUTPUT", len(whole) - 1):
            self.check_missing(("out", whole), "USAGE_FAILED")
        with mock.patch.object(usage, "OUTPUT", len(whole)):
            logs, _ = model_trial(self, UsageEnv(("out", whole)), Ctx())
        self.assertIsNone(harness_json(logs)["usage"]["error"])

    def test_the_names_of_skipped_files_are_bounded_and_the_rest_counted(self):
        """@ac(WF-126:AC-03)"""
        usage = usage_mod(self)
        _, skipped = usage.read_output(doc(skipped=[("p" * 5000, "w" * 5000)] * 150))
        self.assertEqual(len(skipped), 101)
        self.assertTrue(all(len(v) <= 300 for s in skipped for v in s.values()))
        self.assertEqual(skipped[-1]["why"], "50 more not listed")

    def test_a_failed_setup_step_reads_no_usage(self):
        """@ac(WF-126:AC-03)"""
        env, ctx = UsageEnv(("out", doc(MAIN)), script=[("install.py", 1, "")]), Ctx()
        _, err = model_trial(self, env, ctx)
        self.assertIsInstance(err, trial_mod(self).StepError)
        self.assertEqual(env.usage_execs(), [])
        self.assertEqual(ctx.sets, [])

    def test_no_model_mode_reads_no_usage(self):
        """@ac(WF-126:AC-03)"""
        env, ctx = UsageEnv(("out", doc(MAIN))), Ctx()
        logs, err = model_trial(self, env, ctx, mode="no-model")
        self.assertIsNone(err)
        self.assertEqual(env.usage_execs(), [])
        self.assertNotIn("usage", harness_json(logs))
        self.assertEqual(ctx.sets, [])


class AgentPassesContext(unittest.TestCase):
    def test_the_harness_agent_passes_harbors_context(self):
        """@ac(WF-126:AC-03)"""
        base = types.ModuleType("harbor.agents.base")

        class BaseAgent:
            def __init__(self, logs_dir=None, model_name=None, **kwargs):
                self.logs_dir, self.model_name = logs_dir, model_name

        base.BaseAgent = BaseAgent
        stubs = {"harbor": types.ModuleType("harbor"), "harbor.agents": types.ModuleType("harbor.agents"),
                 "harbor.agents.base": base}
        import bench.harness_trial  # noqa: F401
        sys.modules.pop("bench.harbor_agents.harness", None)
        try:
            with mock.patch.dict(sys.modules, stubs):
                import importlib
                agent_mod = importlib.import_module("bench.harbor_agents.harness")
                calls = []

                async def fake_run(*args, **kwargs):
                    calls.append(kwargs)

                with mock.patch.object(agent_mod.harness_trial, "run", fake_run):
                    agent = agent_mod.HarnessAgent(Path("/tmp/logs"), "m", task_dir="/tmp/t", mode="model")
                    ctx = Ctx()
                    asyncio.run(agent.run("do it", object(), ctx))
                self.assertEqual(len(calls), 1)
                self.assertIs(calls[0].get("context"), ctx)
        finally:
            sys.modules.pop("bench.harbor_agents.harness", None)


# ── the usage command on this host (its reader is stdlib Python) ─────────────────


class UsageCommandHere(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="wf126-reader-")
        self.addCleanup(tmp.cleanup)
        self.store, self.cwd = Path(tmp.name) / "store", Path(tmp.name) / "cwd"
        self.store.mkdir()
        self.cwd.mkdir()

    def test_the_total_cap_adds_up_over_the_files(self):
        """@ac(WF-126:AC-03)"""
        usage = usage_mod(self)
        for name, size in (("a", 600), ("b", 600), ("c", 100)):
            (self.store / f"{name}.jsonl").write_text(name * size)
        p = subprocess.run(usage.usage_command(str(self.store), per_file=1000, total=1000), shell=True,
                           cwd=self.cwd, capture_output=True, text=True, timeout=60)
        texts, skipped = usage.read_output(p.stdout)
        self.assertEqual(texts, ["a" * 600, "c" * 100])
        self.assertEqual(skipped, [{"path": "b.jsonl", "why": "over the total cap"}])

    def test_the_default_caps_are_64_and_256_mib(self):
        """@ac(WF-126:AC-03)"""
        self.assertTrue(usage_mod(self).usage_command("x").endswith(f" x {64 * 2**20} {256 * 2**20}"))

    def test_the_reader_ignores_a_module_planted_where_it_runs(self):
        """@ac(WF-126:AC-03)"""
        usage = usage_mod(self)
        (self.cwd / "json.py").write_text("print('PLANTED')\ndef dumps(x): return 'PLANTED'\n")
        p = subprocess.run(usage.usage_command(str(self.store)), shell=True, cwd=self.cwd,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(usage.read_output(p.stdout), ([], []))

    def test_the_reader_writes_everything_to_a_non_blocking_stdout(self):
        """@ac(WF-126:AC-03)"""
        usage = usage_mod(self)
        (self.store / "a.jsonl").write_text("x" * 2_000_000)  # far more than a pipe holds
        r, w = os.pipe()
        os.set_blocking(w, False)  # as Claude Code leaves the stdout it shared
        with open(r, "rb") as out:
            p = subprocess.Popen(usage.usage_command(str(self.store)), shell=True, cwd=self.cwd, stdout=w,
                                 stderr=subprocess.PIPE)
            os.close(w)
            time.sleep(0.5)  # the pipe fills before anything is read
            body = out.read().decode()
            _, err = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 0, err.decode()[-500:])
        self.assertEqual(usage.read_output(body), (["x" * 2_000_000], []))


# ── the usage command in the task image (real Docker, no model) ──────────────────

PLANT = """set -e
d="$HOME/.claude/projects/-app"
mkdir -p "$d/sess1/subagents"
printf '%s\\n%s' "$A1" "$A2" > "$d/first.jsonl"
printf '%s\\n' "$B1" > "$d/second.jsonl"
printf '%s\\n' "$C1" > "$d/sess1/subagents/x.jsonl"
echo MARKERCONTENT-7f3a > "$HOME/marker.txt"
ln -s "$HOME/marker.txt" "$d/link.jsonl"
mkfifo "$d/pipe.jsonl"
head -c 3000 /dev/zero | tr '\\0' 'x' > "$d/big.jsonl"
"""


class UsageCommandInTheImage(unittest.TestCase):
    def run_command(self, **caps):
        require_docker(self)
        mod, usage = trial_mod(self), usage_mod(self)
        lines = {"A1": assistant("a1", output=1), "A2": assistant("a2", output=2),
                 "B1": assistant("b1", output=4), "C1": assistant("c1", "claude-haiku-5-5", output=8)}
        extra = ["--network", "none"]
        for k, v in lines.items():
            extra += ["-e", f"{k}={v}"]
        script = PLANT + mod.usage_command(**caps)
        p = subprocess.run(["docker", "run", "--rm", *extra, image(self), "sh", "-c", script],
                           capture_output=True, text=True, timeout=mod.USAGE_TIMEOUT)
        self.assertEqual(p.returncode, 0, p.stderr[-2000:])
        self.assertNotIn("MARKERCONTENT", p.stdout)
        texts, skipped = usage.read_output(p.stdout)
        return usage, texts, {s["path"].rsplit("/", 1)[-1]: s["why"] for s in skipped}

    def test_only_regular_jsonl_files_are_read(self):
        """@ac(WF-126:AC-03)"""
        usage, texts, skipped = self.run_command(per_file=1000)
        self.assertEqual(usage.summarize(texts)["n_output_tokens"], 1 + 2 + 4 + 8)
        self.assertEqual(set(skipped), {"link.jsonl", "pipe.jsonl", "big.jsonl"})
        for why in skipped.values():
            self.assertTrue(why)

    def test_files_past_the_total_cap_are_skipped_and_named(self):
        """@ac(WF-126:AC-03)"""
        usage, texts, skipped = self.run_command(per_file=1000, total=1)
        self.assertEqual(texts, [])
        self.assertTrue({"first.jsonl", "second.jsonl", "x.jsonl"} <= set(skipped), skipped)


if __name__ == "__main__":
    unittest.main()
