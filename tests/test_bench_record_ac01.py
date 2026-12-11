"""WF-100 AC-01: a finished trial has a full record.  @ac(WF-100:AC-01)"""

import unittest

from bench_record_support import (EXPECTED, HARBOR_VERSION, MACHINE, PHASE_KEYS, REPEAT, STDOUT_FAILED,
                                  STDOUT_OK, TASK_NAME, build, full_store, task, tmpdir, trial)


class FullRecord(unittest.TestCase):
    def _record(self, stdout):
        root = tmpdir(self)
        return build(self, trial(root, stdout=stdout), task(root))

    def test_every_measure_has_its_hand_computed_value(self):
        for stdout, passed in ((STDOUT_OK, 1.0), (STDOUT_FAILED, 0.5)):
            with self.subTest(tests_passed=passed):
                record = self._record(stdout)
                self.assertEqual(record["measures"], {**EXPECTED, "tests_passed": passed})

    def test_identity_fingerprint_and_bookkeeping(self):
        record = self._record(STDOUT_OK)
        self.assertEqual(record["task"], TASK_NAME)
        self.assertEqual(record["repeat"], REPEAT)
        self.assertEqual(record["fingerprint"], {"model": "m", "harness_tree": "t", "task_hash": "abc",
                                                 "harbor_version": HARBOR_VERSION, "machine": MACHINE})
        never_ended = [k for k in PHASE_KEYS if k not in ("minutes_red", "minutes_green")]
        self.assertEqual(sorted(record["missing"]), sorted(never_ended))
        self.assertTrue(all(str(v).strip() for v in record["missing"].values()))
        self.assertEqual(record["store"], {"records": len(full_store()), "unreadable": 0})
        self.assertIsNone(record["error"])


if __name__ == "__main__":
    unittest.main()
