"""WF-100 AC-01: a finished trial has a full record.  @ac(WF-100:AC-01)"""

import copy
import unittest

from bench_record_support import (EXPECTED, HARBOR_VERSION, MACHINE, PHASE_KEYS, REPEAT, RESULT, STDOUT_FAILED,
                                  STDOUT_OK, TASK_NAME, build, full_store, rec, resolution, stamp, store_text,
                                  task, tmpdir, trial)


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



class RulesPinned(unittest.TestCase):
    """G2 tdd review: each rule of the measure table against the value that tells it apart."""

    def _build(self, **overrides):
        root = tmpdir(self)
        return build(self, trial(root, **overrides), task(root))

    def test_a_zero_reward_is_a_failed_pass_not_a_missing_one(self):
        result = copy.deepcopy(RESULT)
        result["verifier_result"]["rewards"]["reward"] = 0.0
        record = self._build(result=result)
        self.assertIs(record["measures"]["pass"], False)

    def test_tests_passed_ignores_expected_failures_and_reads_skipped_after_ok(self):
        for tail, value in (("FAILED (failures=1, expected failures=2)", 5 / 6), ("OK (skipped=1)", 5 / 6),
                            ("OK (expected failures=1)", 1.0)):
            with self.subTest(tail):
                record = self._build(stdout=f"\nRan 6 tests in 0.01s\n\n{tail}\n")
                self.assertAlmostEqual(record["measures"]["tests_passed"], value)

    def test_a_block_resolved_otherwise_than_amended_is_drift(self):
        block = rec("scope_block", path="a.py", reason="out_of_scope")
        record = self._build(store=store_text([block, resolution(block["id"], stamp(1), "declined")]))
        self.assertEqual(record["measures"]["scope_blocks_amended"], 0)
        self.assertEqual(record["measures"]["scope_blocks_drift"], 1)

    def test_a_blank_resolution_after_an_answer_reopens_the_pause(self):
        pause = rec("human_pause", at=stamp(0), id="pz", **{"class": "routing", "question": "q?"})
        record = self._build(store=store_text([pause, resolution("pz", stamp(5), "A"),
                                               resolution("pz", stamp(6), "  ")]))
        self.assertEqual(record["measures"]["pause_minutes"], 0)


if __name__ == "__main__":
    unittest.main()
