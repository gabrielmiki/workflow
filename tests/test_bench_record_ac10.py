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


if __name__ == "__main__":
    unittest.main()
