"""WF-101 AC-11: compare's CLI refuses a bad records file without a traceback (WF-96 FU-3).
@ac(WF-101:AC-11)"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from bench_ab_support import ROOT

GOOD = {"task": "t1", "repeat": 1,
        "fingerprint": {"model": "m", "harness_tree": "B", "task_hash": "h", "harbor_version": "0.28.0",
                        "machine": "x"},
        "measures": {"pass": True}}
BAD = {
    "missing": None,
    "not json": b"{not json\n",
    "array": b"[1, 2]\n",
    "undirected": (json.dumps({**GOOD, "fingerprint": {**GOOD["fingerprint"], "harness_tree": "A"},
                               "measures": {"pass": True, "mystery": 1}}) + "\n").encode(),
    "no fingerprint": b"{}\n",
    "not utf-8": b"\xff\xfe\x00bad\n",
}


class BadFiles(unittest.TestCase):
    def test_each_bad_file_exits_2_with_a_refusal_and_no_report(self):
        """@ac(WF-101:AC-11)"""
        for name, data in BAD.items():
            with self.subTest(name), tempfile.TemporaryDirectory(prefix="wf101-cmp-") as tmp:
                tmp = Path(tmp)
                bad, good, out = tmp / "a.jsonl", tmp / "b.jsonl", tmp / "R.md"
                if data is not None:
                    bad.write_bytes(data)
                good.write_text(json.dumps(GOOD) + "\n")
                p = subprocess.run([sys.executable, str(ROOT / "bench" / "compare.py"), str(bad), str(good),
                                    "--out", str(out)], capture_output=True, text=True, timeout=60)
                self.assertEqual(p.returncode, 2, p.stderr)
                self.assertTrue(p.stderr.startswith("compare: refused:"), p.stderr)
                self.assertNotIn("Traceback", p.stderr)
                self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
