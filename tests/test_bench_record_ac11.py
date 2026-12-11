"""WF-100 AC-11: written records load into the comparison.  @ac(WF-100:AC-11)"""

import copy
import unittest

from bench_record_support import EXPECTED, HARNESS, RESULT, module, task, tmpdir, trial, write


def results(case, tree, *, missing):
    folder = tmpdir(case, "wf100-results-")
    result = copy.deepcopy(RESULT)
    del result["config"]  # fingerprint.model is null on both sides
    if missing:
        result["agent_result"] = None
    harness = copy.deepcopy(HARNESS)
    harness["harness_tree"] = tree
    t = task(tmpdir(case))
    trials = [(trial(folder, name=f"t{i}", result=result, harness=harness), t, i) for i in (1, 2)]
    return write(case, folder, trials, {})


class LoadsIntoCompare(unittest.TestCase):
    def test_compare_reads_what_write_wrote(self):
        a = results(self, "tree-a", missing=False)
        b = results(self, "tree-b", missing=True)
        report = tmpdir(self) / "report.md"
        rc = module(self, "compare").main([str(a), str(b), "--out", str(report)])
        self.assertEqual(rc, 0)
        text = report.read_text()
        for name in EXPECTED:
            self.assertIn(f"| {name} |", text, name)


if __name__ == "__main__":
    unittest.main()
