"""WF-155 AC-01: a trial keeps the agent's transcript, redacted, however it ends."""

import asyncio
import os
import tempfile
import unittest
from pathlib import Path

from bench_budget_support import CYCLE, BudgetEnv, short
from bench_harness_support import INSTRUCTION, TASK
from bench_real_support import Ctx, UsageEnv, assistant, doc, harness_json, logs_dir, text, trial_mod
from bench_record_support import holding, walk_bytes

NAME = "transcript.jsonl"
CRED = 'apikey-WF155-"q"-\\z-0123456789'  # a quote and a backslash: its JSON form differs from the raw one
ESCAPED = 'apikey-WF155-\\"q\\"-\\\\z-0123456789'
FORMAT = "sk-ant-abcdefghijklmnopqrstuvwx"  # the token format, not in the environment
ENV = {"ANTHROPIC_API_KEY": CRED}
FORMS = {"raw": CRED, "json-escaped": ESCAPED, "format": FORMAT}
EXPENSIVE = 800_000  # output tokens: $8 at sonnet 5.5's $10 a million

FIRST = "first file, in reader order"
SECOND = "second file"


def first(output=1):
    # The assistant line holds the credential JSON-escaped, as Claude Code writes it; the plain line, raw.
    return text(assistant("m1", output=output, text=f"{FIRST} {CRED} end"), f"raw {CRED} end", final_newline=False)


def second():
    return text(f"{SECOND} {FORMAT} done")


def read(output=1):
    """The usage command's output: two transcripts, and a file the reader left out."""
    return doc(first(output), second(), skipped=[("huge.jsonl", "over the per-file cap")])


def expected(output=1):
    """What the transcript file must hold: both texts whole, a newline between, every form redacted."""
    joined = first(output) + "\n" + second()
    for value in (CRED, ESCAPED, FORMAT):
        joined = joined.replace(value, "[REDACTED]")
    return joined


class Raising(UsageEnv):
    """The cycle's exec raises, as a lost container does."""

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        if CYCLE in command:
            self.raw.append((command, cwd, env, timeout_sec))
            raise RuntimeError("the container was lost")
        return await super().exec(command, cwd=cwd, env=env, timeout_sec=timeout_sec, user=user)


def run_trial(case, env, *, logs=None, cost_cap=None, cancel_when=None):
    """One model trial with ``auth="api-key"`` and ``ENV``; returns ``(logs, exception or None)``."""
    mod = trial_mod(case)
    logs = logs_dir(case) if logs is None else logs
    env.stop_command = getattr(mod, "STOP_COMMAND", None)

    async def go_():
        coro = mod.run(env, INSTRUCTION, ref="HEAD", task_dir=TASK, mode="model", model="claude-sonnet-5-5",
                       logs_dir=logs, auth="api-key", environ=ENV, context=Ctx(), cost_cap=cost_cap)
        if cancel_when is None:
            return await asyncio.wait_for(coro, 30)
        task = asyncio.create_task(coro)
        await asyncio.wait_for(cancel_when(env).wait(), 30)
        task.cancel()
        with case.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(asyncio.shield(task), 30)

    with short(mod):
        try:
            asyncio.run(go_())
        except (TypeError, AttributeError, NameError, ImportError):
            raise
        except Exception as e:
            return logs, e
    return logs, None


class TheTranscript(unittest.TestCase):
    def check_kept(self, logs):
        path = Path(logs) / NAME
        self.assertTrue(path.is_file() and not path.is_symlink(), f"no {NAME} in the trial's folder")
        self.assertEqual(path.read_text(), expected(), "the transcript is not the reader's texts, redacted")
        files, _ = walk_bytes(logs)
        for form, value in FORMS.items():
            with self.subTest(form=form):
                self.assertEqual(holding(logs, value), [], f"{form} credential left in a file")
        self.assertNotIn(b"huge.jsonl", files[NAME], "a skipped file's name is in the transcript")

    def test_a_finished_trial_keeps_it(self):
        """@ac(WF-155:AC-01)"""
        logs, error = run_trial(self, UsageEnv(("out", read())))
        self.assertIsNone(error)
        self.check_kept(logs)

    def test_a_trial_capped_by_cost_keeps_it(self):
        """@ac(WF-155:AC-01)"""
        env = BudgetEnv([read(EXPENSIVE)], hold=CYCLE)
        logs, error = run_trial(self, env, cost_cap=8.0)
        self.assertIsNone(error)
        self.assertEqual(harness_json(logs)["capped"], {"by": "cost", "limit": 8.0})
        path = Path(logs) / NAME
        self.assertTrue(path.is_file(), f"no {NAME} in the trial's folder")
        self.assertEqual(path.read_text(), expected(EXPENSIVE))

    def test_a_trial_capped_by_time_keeps_it(self):
        """@ac(WF-155:AC-01)"""
        logs, error = run_trial(self, UsageEnv(("out", read()), script=[(CYCLE, 124, "")]))
        self.assertIsNone(error)
        self.assertEqual(harness_json(logs)["capped"]["by"], "time")
        self.check_kept(logs)

    def test_a_cancelled_trial_keeps_it(self):
        """@ac(WF-155:AC-01)"""
        env = BudgetEnv([read()], hold=CYCLE, never=True)
        logs, error = run_trial(self, env, cost_cap=8.0, cancel_when=lambda e: e.holding)
        self.assertIsNone(error)
        self.check_kept(logs)

    def test_a_trial_whose_cycle_raises_keeps_it(self):
        """@ac(WF-155:AC-01)"""
        logs, error = run_trial(self, Raising(("out", read())))
        self.assertIsInstance(error, RuntimeError)
        self.check_kept(logs)

    def test_a_link_planted_at_its_name_is_replaced_not_followed(self):
        """@ac(WF-155:AC-01)"""
        with tempfile.TemporaryDirectory(prefix="wf155-outside-") as outside:
            target = Path(outside) / "target.txt"
            target.write_text("untouched\n")
            logs = logs_dir(self)
            os.symlink(target, logs / NAME)
            _, error = run_trial(self, UsageEnv(("out", read())), logs=logs)
            self.assertIsNone(error)
            self.assertEqual(target.read_text(), "untouched\n", "the transcript was written through the link")
            self.check_kept(logs)

    def test_a_folder_planted_at_its_name_does_not_lose_the_accounting(self):
        """@ac(WF-155:AC-01) the diagnostic file must not cost the usage, the totals or harness.json"""
        logs = logs_dir(self)
        (logs / NAME).mkdir()
        ctx = Ctx()
        mod = trial_mod(self)
        env = UsageEnv(("out", read(EXPENSIVE)))
        with short(mod):
            asyncio.run(asyncio.wait_for(mod.run(
                env, INSTRUCTION, ref="HEAD", task_dir=TASK, mode="model", model="claude-sonnet-5-5", logs_dir=logs,
                auth="api-key", environ=ENV, context=ctx), 30))
        usage = harness_json(logs)["usage"]
        self.assertAlmostEqual(usage["cost_usd"], 8.0)
        self.assertAlmostEqual(ctx.cost_usd, 8.0)
        self.assertEqual(holding(logs, CRED), [])

    def test_the_whole_run_scrub_redacts_a_planted_unredacted_file(self):
        """@ac(WF-155:AC-01) a regression pin: the second layer holds with the first bypassed"""
        from bench import scrub
        logs = logs_dir(self)
        (logs / NAME).write_text(f"{FIRST} {CRED} {ESCAPED} {FORMAT}\n")
        scrub.scrub(logs, scrub.secrets(ENV))
        for form, value in FORMS.items():
            with self.subTest(form=form):
                self.assertEqual(holding(logs, value), [])
        self.assertIn(FIRST, (logs / NAME).read_text())


class NoTranscript(unittest.TestCase):
    """A trial whose transcripts cannot be read, or hold nothing, leaves no file."""

    def check_none(self, usage, error, script=()):
        mod = trial_mod(self)
        logs = logs_dir(self)
        self.assertFalse((logs / NAME).exists())
        env = UsageEnv(usage, script=[(CYCLE, 3, "PREFLIGHT OK\n"), *script])
        _, raised = run_trial(self, env, logs=logs)
        self.assertIsNone(raised)
        self.assertFalse((logs / NAME).exists(), f"{NAME} exists with nothing read")
        record_ = harness_json(logs)
        self.assertEqual(record_["usage"]["error"], getattr(mod, error) if error else None)
        self.assertIsNone(record_["error"])  # cycle_exit 3 after a good preflight: the WF-107 shape

    def test_a_failed_read(self):
        """@ac(WF-155:AC-01)"""
        self.check_none(("rc", 1, "boom"), "USAGE_FAILED")

    def test_a_read_that_times_out(self):
        """@ac(WF-155:AC-01)"""
        self.check_none(("raise", RuntimeError("Command timed out after 120 seconds")), "USAGE_TIMED_OUT")

    def test_a_container_that_does_not_answer(self):
        """@ac(WF-155:AC-01)"""
        self.check_none(("raise", OSError("gone")), "USAGE_LOST")

    def test_a_read_with_no_texts(self):
        """@ac(WF-155:AC-01)"""
        self.check_none(("out", doc(skipped=[("huge.jsonl", "over the per-file cap")])), None)

    def test_a_setup_that_fails_writes_none(self):
        """@ac(WF-155:AC-01)"""
        from bench.harness_trial import StepError
        logs, error = run_trial(self, UsageEnv(("out", read()), script=[("install.py", 1, "")]))
        self.assertIsInstance(error, StepError)
        self.assertFalse((logs / NAME).exists())


if __name__ == "__main__":
    unittest.main()
