"""WF-96 AC-08: the command writes the same report twice (the bootstrap seed is fixed)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from bench_support import ROOT, noisy_cost_sets, write_jsonl

SCRIPT = ROOT / "bench" / "compare.py"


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
                                   cwd=tmp, capture_output=True, text=True)
                    for out in ("R1.md", "R2.md")]

            self.assertEqual([p.returncode for p in runs], [0, 0], [p.stderr for p in runs])
            r1, r2 = tmp / "R1.md", tmp / "R2.md"
            self.assertTrue(r1.exists() and r2.exists(), "a report was not written")
            self.assertEqual(r1.read_bytes(), r2.read_bytes())
            cost = [line for line in r1.read_text().splitlines() if line.startswith("| cost_usd |")]
            self.assertEqual(len(cost), 1, "no single cost_usd row")
            self.assertIn("| inconclusive |", cost[0])


if __name__ == "__main__":
    unittest.main()
