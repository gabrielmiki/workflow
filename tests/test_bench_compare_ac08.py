"""WF-96 AC-08: the command writes the same report twice (the bootstrap seed is fixed)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from bench_support import ROOT, noisy_cost_sets, record_set, write_jsonl

SCRIPT = ROOT / "bench" / "compare.py"
TIMEOUT = 60  # seconds: a stalled command fails the test instead of hanging the gate


class CommandIsDeterministic(unittest.TestCase):
    def test_two_runs_of_the_command_write_byte_identical_reports(self):
        """@ac(WF-96:AC-08)"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            a, b = noisy_cost_sets()
            write_jsonl(tmp / "A.jsonl", a)
            write_jsonl(tmp / "B.jsonl", b)
            (tmp / "F.json").write_text(json.dumps({"cost_usd": 0.20}))

            runs = [subprocess.run([sys.executable, str(SCRIPT), "A.jsonl", "B.jsonl",
                                    "--noise-floor", "F.json", "--out", out],
                                   cwd=tmp, capture_output=True, text=True, timeout=TIMEOUT)
                    for out in ("R1.md", "R2.md")]

            self.assertEqual([p.returncode for p in runs], [0, 0], [p.stderr for p in runs])
            r1, r2 = tmp / "R1.md", tmp / "R2.md"
            self.assertTrue(r1.exists() and r2.exists(), "a report was not written")
            self.assertEqual(r1.read_bytes(), r2.read_bytes())
            cost = [line for line in r1.read_text().splitlines() if line.startswith("| cost_usd |")]
            self.assertEqual(len(cost), 1, "no single cost_usd row")
            self.assertIn("| inconclusive |", cost[0])

    def test_the_command_applies_the_noise_floor_file(self):
        """@ac(WF-96:AC-08) --noise-floor is read: a 0.10 saving is inside the file's 0.20"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            write_jsonl(tmp / "A.jsonl", record_set("A", cost_usd=1.00))
            write_jsonl(tmp / "B.jsonl", record_set("B", cost_usd=0.90))
            (tmp / "F.json").write_text(json.dumps({"cost_usd": 0.20}))
            verdicts = []
            for extra, out in (([], "R0.md"), (["--noise-floor", "F.json"], "RF.md")):
                run = subprocess.run([sys.executable, str(SCRIPT), "A.jsonl", "B.jsonl", *extra,
                                      "--out", out], cwd=tmp, capture_output=True, text=True, timeout=TIMEOUT)
                self.assertEqual(run.returncode, 0, run.stderr)
                cost = [l for l in (tmp / out).read_text().splitlines() if l.startswith("| cost_usd |")]
                verdicts.append(cost[0].split("|")[4].strip())

            self.assertEqual(verdicts, ["better", "no difference"])


if __name__ == "__main__":
    unittest.main()
