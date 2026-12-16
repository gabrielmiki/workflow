"""WF-101 AC-10: a fingerprint mismatch refuses the report and keeps the records.  @ac(WF-101:AC-10)"""

import json
import unittest

from bench_ab_support import TIP, TOKENS, ab_mod, rev, run, the_run, world, argv
from bench_record_support import holding


class Mismatch(unittest.TestCase):
    def test_a_different_model_on_one_side_exits_2_and_writes_no_report(self):
        """@ac(WF-101:AC-10)"""
        ab_mod(self)
        w = world(self, tasks=("t1",))
        plan = {f"t1:model:{rev(w.repo, TIP)}": {"reward": 1.0, "model": "another-model"}}
        (w.tmp / "logs" / "plan.json").write_text(json.dumps(plan))
        w.environ["FAKE_HARBOR_ECHO"] = "1"
        code, out, err = run(self, w, argv(w))
        self.assertEqual(code, 2, f"{out}\n{err}")
        self.assertIn("model", err)
        run_dir = the_run(self, w)
        self.assertTrue((run_dir / "a" / "records.jsonl").is_file())
        self.assertTrue((run_dir / "b" / "records.jsonl").is_file())
        self.assertFalse((run_dir / "report.md").exists())
        self.assertTrue(list(run_dir.rglob("echo.txt")), "the fake echoed nothing")
        for value in TOKENS.values():
            self.assertEqual(holding(run_dir, value), [])


if __name__ == "__main__":
    unittest.main()
