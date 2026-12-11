"""WF-97 AC-05: every task file the agent or the verifier reads carries the suite's canary."""

import re
import unittest

from bench_smoke_support import ROOT

TASKS = ROOT / "bench" / "tasks"
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


class CanaryEverywhere(unittest.TestCase):
    def test_every_instruction_solution_and_hidden_test_file_holds_the_canary(self):
        """@ac(WF-97:AC-05)"""
        self.assertTrue((TASKS / "CANARY").is_file(), "bench/tasks/CANARY is missing")
        lines = [ln for ln in (TASKS / "CANARY").read_text().splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, "CANARY must hold exactly one non-blank line")
        canary = lines[0].strip()
        self.assertGreaterEqual(len(canary), 32)
        self.assertRegex(canary, UUID)

        tasks = sorted(p.parent for p in TASKS.glob("*/task.toml"))
        self.assertIn("plain-feature", [t.name for t in tasks])
        files = []
        for task in tasks:
            files.append(task / "instruction.md")
            for sub in ("solution", "tests"):
                files.extend(p for p in sorted((task / sub).rglob("*")) if p.is_file())
        self.assertGreater(len(files), len(tasks), "no solution or test file found")
        missing = [str(f.relative_to(ROOT)) for f in files
                   if not f.is_file() or canary not in f.read_text(errors="replace")]
        self.assertEqual(missing, [], "files without the canary")


if __name__ == "__main__":
    unittest.main()
