"""WF-96 AC-04: different fingerprints are refused, naming the field, and no report is written."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from bench_support import compare, record_set, write_jsonl


def _set_b(records, **changes):
    for r in records:
        r["fingerprint"].update(changes)
    return records


def model(a, b):
    return a, _set_b(b, model="model-y")


def harbor_version(a, b):
    return a, _set_b(b, harbor_version="0.1-test")


def machine(a, b):
    return a, _set_b(b, machine="bench-label-2")


def task_hash(a, b):
    for r in b:
        if r["task"] == "t3":
            r["fingerprint"]["task_hash"] = "hash-t3-changed"
    return a, b


def tasks(a, b):
    return a, [r for r in b if r["task"] != "t5"]


def harness_tree(a, b):
    a[4]["fingerprint"]["harness_tree"] = "tree-A2"
    return a, b


EXAMPLES = {"model": model, "harbor_version": harbor_version, "machine": machine,
            "task_hash": task_hash, "tasks": tasks, "harness_tree": harness_tree}


class FingerprintsRefused(unittest.TestCase):
    def test_a_fingerprint_difference_is_refused_naming_the_field(self):
        """@ac(WF-96:AC-04)"""
        for field, differ in EXAMPLES.items():
            with self.subTest(field), tempfile.TemporaryDirectory() as tmp:
                a, b = differ(record_set("A", cost_usd=1.0), record_set("B", cost_usd=1.0))
                path_a = write_jsonl(Path(tmp) / "A.jsonl", a)
                path_b = write_jsonl(Path(tmp) / "B.jsonl", b)
                report = Path(tmp) / "REPORT.md"
                self.assertFalse(report.exists())
                err = io.StringIO()

                with contextlib.redirect_stderr(err):
                    code = compare.main([str(path_a), str(path_b), "--out", str(report)])

                self.assertEqual(code, 2)
                self.assertIn(field, err.getvalue())
                for other in EXAMPLES.keys() - {field}:
                    self.assertNotIn(other, err.getvalue(), "names a field that does not differ")
                self.assertFalse(report.exists(), "a report was written")


if __name__ == "__main__":
    unittest.main()
