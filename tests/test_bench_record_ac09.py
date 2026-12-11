"""WF-100 AC-09: a store the parser cannot read is flagged, not read as quiet (WF-99 FU-4).
@ac(WF-100:AC-09)"""

import json
import unittest

from bench_record_support import (PHASE_KEYS, SIGNAL_MEASURES, assert_missing, build, rec, task, tmpdir,
                                  trial)

COUNTS = [m for m in SIGNAL_MEASURES if m not in PHASE_KEYS and m not in ("pause_minutes", "context_tokens_max")]


class UnreadableStore(unittest.TestCase):
    def _record(self, text):
        root = tmpdir(self)
        return build(self, trial(root, store=text), task(root))

    def test_each_unreadable_shape_is_counted_and_skipped(self):
        readable = [rec("gate_failure"), rec("gate_failure"), rec("compaction")]
        no_type = rec("abort")
        del no_type["type"]
        bad_ticket = rec("abort")
        bad_ticket["ticket"] = 5
        no_id = rec("human_pause", **{"class": "routing", "question": "q?"})
        del no_id["id"]
        no_ref = rec("resolution", ticket="-", resolution="A")
        lines = [json.dumps(r) for r in readable] + [
            "{not json", json.dumps(["an", "array"]), json.dumps(no_id), json.dumps(no_type),
            json.dumps(bad_ticket), json.dumps(no_ref), ""]
        record = self._record("\n".join(lines) + "\n")
        self.assertEqual(record["store"], {"records": 3, "unreadable": 6})
        self.assertEqual(record["measures"]["gate_failures"], 2)
        self.assertEqual(record["measures"]["compactions"], 1)
        self.assertEqual(record["measures"]["human_pauses"], 0)
        self.assertEqual(record["measures"]["aborts"], 0)

    def test_a_wholly_unreadable_store_is_missing(self):
        record = self._record("nope\n{\n]]\nstill not\n")
        self.assertEqual(record["store"], {"records": 0, "unreadable": 4})
        assert_missing(self, record, SIGNAL_MEASURES)
        for m in SIGNAL_MEASURES:
            self.assertIn("unreadable", record["missing"][m], m)

    def test_an_empty_store_is_a_real_store(self):
        record = self._record("")
        self.assertEqual(record["store"], {"records": 0, "unreadable": 0})
        for m in COUNTS:
            self.assertEqual(record["measures"][m], 0, m)
            self.assertIsNotNone(record["measures"][m], m)
        self.assertEqual(record["measures"]["pause_minutes"], 0)
        assert_missing(self, record, ["context_tokens_max", *PHASE_KEYS])



class HostileShapes(unittest.TestCase):
    """G2 tdd review: store content the agent controls never makes build raise."""

    def test_odd_shapes_are_unreadable_or_ignored_and_build_returns(self):
        list_ref = rec("resolution", ticket="-", ref=["a"], resolution="amended")
        list_id = rec("scope_block", path="a.py", reason="out_of_scope")
        list_id["id"] = ["x"]
        lines = [json.dumps(rec("gate_failure")), json.dumps(list_ref), json.dumps(list_id),
                 "[" * 100000, "1" * 5000]
        root = tmpdir(self)
        record = build(self, trial(root, store="\n".join(lines) + "\n"), task(root))
        self.assertEqual(record["store"], {"records": 2, "unreadable": 3})
        self.assertEqual(record["measures"]["scope_blocks_drift"], 1)
        self.assertEqual(record["measures"]["gate_failures"], 1)

    def test_a_result_json_too_large_for_the_parser_is_missing(self):
        root = tmpdir(self)
        record = build(self, trial(root, result='{"task_checksum": ' + "1" * 5000 + "}"), task(root))
        assert_missing(self, record, ["pass"])


if __name__ == "__main__":
    unittest.main()
