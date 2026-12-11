"""WF-100 AC-10: a model-mode trial copies its store.  @ac(WF-100:AC-10)

The recording env answers by first substring; the store copy's absolute path holds
``/app/work/signals``, which the human's own relative ``cat work/signals/signals.jsonl`` does not."""

import unittest
from pathlib import Path

from bench_harness_support import RecordingEnv, run_steps

MODEL = "claude-sonnet-5-5"
STORE = ('{"id": "a1", "at": "2026-12-11T10:00:00+00:00", "type": "phase", "ticket": "BENCH-1", "detail": {}}\n'
         '{"id": "a2", "at": "2026-12-11T10:01:00+00:00", "type": "gate_failure", "ticket": "BENCH-1", "detail": {}}\n')


class StoreCopy(unittest.TestCase):
    def test_the_store_is_copied_byte_for_byte(self):
        env = RecordingEnv([("/app/work/signals", 0, STORE)])
        logs, err = run_steps(self, env, mode="model", model=MODEL)
        self.assertIsNone(err)
        path = Path(logs) / "signals.jsonl"
        self.assertTrue(path.is_file(), "no signals.jsonl in the trial's logs")
        self.assertEqual(path.read_bytes(), STORE.encode())

    def test_no_store_no_file(self):
        env = RecordingEnv([("/app/work/signals", 1, "")])
        logs, err = run_steps(self, env, mode="model", model=MODEL)
        self.assertIsNone(err)
        self.assertTrue(any("/app/work/signals" in c[1] for c in env.execs()), "the store was never read")
        self.assertFalse((Path(logs) / "signals.jsonl").exists())



class PlantedLinks(unittest.TestCase):
    """The trial's logs folder is bind-mounted into the container (Harbor's agent dir): the agent
    can plant a link where the host later writes. The host must replace the link, never follow it
    (G2 security review, P1)."""

    def test_a_planted_link_is_replaced_not_followed(self):
        import asyncio
        import importlib
        import tempfile

        from bench_harness_support import INSTRUCTION, TASK

        outside = Path(tempfile.mkdtemp(prefix="wf100-outside-"))
        logs = Path(tempfile.mkdtemp(prefix="wf100-logs-"))
        self.addCleanup(__import__("shutil").rmtree, outside)
        self.addCleanup(__import__("shutil").rmtree, logs)
        victims = {name: outside / f"{name}.victim" for name in ("signals.jsonl", "harness.json")}
        for v in victims.values():
            v.write_text("host file\n")

        class Agent(RecordingEnv):
            async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
                if "h cycle" in command:  # the agent runs: it plants the links
                    for name, victim in victims.items():
                        (logs / name).unlink(missing_ok=True)
                        (logs / name).symlink_to(victim)
                return await super().exec(command, cwd=cwd, env=env, timeout_sec=timeout_sec, user=user)

        env = Agent([("/app/work/signals", 0, STORE)])
        mod = importlib.import_module("bench.harness_trial")
        asyncio.run(mod.run(env, INSTRUCTION, ref="HEAD", task_dir=TASK, mode="model", model=MODEL,
                            logs_dir=logs))
        for name, victim in victims.items():
            self.assertEqual(victim.read_text(), "host file\n", f"{name} followed the planted link")
            self.assertFalse((logs / name).is_symlink(), f"{name} is still a link")
            self.assertTrue((logs / name).is_file(), name)
        self.assertEqual((logs / "signals.jsonl").read_bytes(), STORE.encode())


class HumanRaises(unittest.TestCase):
    def test_the_store_is_copied_when_the_human_raises(self):
        class Broken(RecordingEnv):
            async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
                if "state show" in command:
                    raise RuntimeError("the container is gone")
                return await super().exec(command, cwd=cwd, env=env, timeout_sec=timeout_sec, user=user)

        env = Broken([("/app/work/signals", 0, STORE)])
        logs, err = run_steps(self, env, mode="model", model=MODEL)
        self.assertIsNotNone(err)
        self.assertEqual((Path(logs) / "signals.jsonl").read_bytes(), STORE.encode())



class NoChmodByName(unittest.TestCase):
    def test_the_mode_is_set_through_the_descriptor(self):
        from unittest import mock
        mod = __import__("bench.harness_trial", fromlist=["os"])
        with mock.patch.object(mod.os, "chmod", side_effect=AssertionError("chmod by name")):
            env = RecordingEnv([("/app/work/signals", 0, STORE)])
            logs, err = run_steps(self, env, mode="model", model=MODEL)
        self.assertIsNone(err)
        self.assertEqual((Path(logs) / "signals.jsonl").read_bytes(), STORE.encode())
        import stat
        for name in ("signals.jsonl", "harness.json"):
            self.assertEqual(stat.S_IMODE((Path(logs) / name).lstat().st_mode), 0o644, name)



class BoundedCopy(unittest.TestCase):
    """Cross-family review F-02: the store copy cannot hang the trial."""

    def test_the_copy_has_a_deadline_and_reads_only_a_regular_file(self):
        class Timed(RecordingEnv):
            timeouts = {}

            async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
                if "/app/work/signals" in command:
                    self.timeouts["store"] = timeout_sec
                return await super().exec(command, cwd=cwd, env=env, timeout_sec=timeout_sec, user=user)

        env = Timed([("/app/work/signals", 0, STORE)])
        logs, err = run_steps(self, env, mode="model", model=MODEL)
        self.assertIsNone(err)
        calls = [c for c in env.calls if c[0] == "exec" and "/app/work/signals" in c[1]]
        self.assertEqual(len(calls), 1)
        self.assertIn("-f /app/work/signals/signals.jsonl", calls[0][1])
        self.assertIn("! -L /app/work/signals/signals.jsonl", calls[0][1])
        self.assertTrue(env.timeouts.get("store"), "the store copy has no deadline")

    def test_a_copy_that_times_out_leaves_no_store_and_the_trial_goes_on(self):
        class Hung(RecordingEnv):
            async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
                if "/app/work/signals" in command:
                    raise RuntimeError(f"Command timed out after {timeout_sec} seconds")
                return await super().exec(command, cwd=cwd, env=env, timeout_sec=timeout_sec, user=user)

        logs, err = run_steps(self, Hung(), mode="model", model=MODEL)
        self.assertIsNone(err)
        self.assertFalse((Path(logs) / "signals.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
