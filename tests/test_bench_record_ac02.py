"""WF-100 AC-02: pass and completed are separate.  @ac(WF-100:AC-02)"""

import copy
import unittest

from bench_record_support import HARNESS, build, task, tmpdir, trial


class PassAndCompleted(unittest.TestCase):
    def test_passing_tests_on_an_unfinished_ticket(self):
        root = tmpdir(self)
        harness = copy.deepcopy(HARNESS)
        harness["human"]["completed"] = False
        harness["human"]["reason"] = "persona cap"
        record = build(self, trial(root, harness=harness), task(root))
        self.assertIs(record["measures"]["pass"], True)
        self.assertIs(record["measures"]["completed"], False)


if __name__ == "__main__":
    unittest.main()
