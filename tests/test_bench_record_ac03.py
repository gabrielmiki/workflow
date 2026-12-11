"""WF-100 AC-03: unreadable measures are missing.  @ac(WF-100:AC-03)"""

import copy
import json
import os
import unittest

from bench_record_support import (EXPECTED, GONE, HARNESS, RESULT, SIGNAL_MEASURES, assert_missing, build,
                                  rec, stamp, store_text, task, tmpdir, trial)

HUMAN = ["completed", "scripted", "persona", "expected_missed"]
HARBOR = ["pass", "cost_usd", "tokens", "minutes"]


def result(**changes):
    r = copy.deepcopy(RESULT)
    for path, value in changes.items():
        node = r
        keys = path.split("__")
        for k in keys[:-1]:
            node = node[k]
        node[keys[-1]] = value
    return r


def no_human():
    h = copy.deepcopy(HARNESS)
    del h["human"]
    return h


def phases(*steps):
    """Phase records for BENCH-1, 2 minutes apart: plan→steps[0]→steps[1]…"""
    out, prev = [], "plan"
    for i, to in enumerate(steps):
        out.append(rec("phase", at=stamp(2 * i), **{"from": prev, "to": to}))
        prev = to
    return store_text(out)


# (name, trial overrides, task text or None, missing measures, fingerprint nulls, measures that change)
ROWS = [
    ("no store", {"store": GONE}, None, SIGNAL_MEASURES, [], {}),
    ("store with one gate_failure", {"store": store_text([rec("gate_failure")])}, None,
     ["context_tokens_max"], [], None),
    ("no result.json", {"result": GONE}, None, HARBOR, ["model", "task_hash"], {}),
    ("result.json not JSON", {"result": '{"task_checksum": "abc", '}, None, HARBOR,
     ["model", "task_hash"], {}),
    ("agent_result null", {"result": result(agent_result=None)}, None, ["cost_usd", "tokens"], [], {}),
    ("n_output_tokens null", {"result": result(agent_result__n_output_tokens=None)}, None, ["tokens"], [], {}),
    ("agent_execution null", {"result": result(agent_execution=None)}, None, ["minutes"], [], {}),
    ("finished_at null", {"result": result(agent_execution__finished_at=None)}, None, ["minutes"], [], {}),
    ("verifier_result null", {"result": result(verifier_result=None)}, None, ["pass"], [], {}),
    ("no test-stdout", {"stdout": GONE}, None, ["tests_passed"], [], {}),
    ("Ran 0 tests", {"stdout": "\nRan 0 tests in 0.000s\n\nOK\n"}, None, ["tests_passed"], [], {}),
    ("no human in harness.json", {"harness": no_human()}, None, HUMAN, [], {}),
    ("no harness.json", {"harness": GONE}, None, HUMAN, ["harness_tree"], {}),
    ("no human.toml", {}, GONE, ["expected_missed"], [], {}),
    ("human.toml rejected", {}, 'intent = "i"\nquestions = "x"\n', ["expected_missed"], [], {}),
    ("phase entered twice", {"store": phases("red", "green", "red", "green", "g2")}, None, [], [], None),
    ("unknown phase", {"store": phases("red", "green", "custom", "g2")}, None, [], [], None),
]


class MissingNeverZero(unittest.TestCase):
    def _build(self, overrides, task_text):
        root = tmpdir(self)
        t = task(root) if task_text is None else task(root, task_text)
        return build(self, trial(root, **overrides), t)

    def test_each_unreadable_source_makes_only_its_measures_missing(self):
        for name, overrides, task_text, missing, nulls, _ in ROWS:
            if _ is None:
                continue  # store-shape rows are checked below
            with self.subTest(name):
                record = self._build(overrides, task_text)
                assert_missing(self, record, missing)
                for field in nulls:
                    self.assertIsNone(record["fingerprint"][field], f"fingerprint.{field}")
                for k, v in EXPECTED.items():
                    if k not in missing:
                        self.assertEqual(record["measures"][k], v, f"{k} changed")

    def test_a_store_with_no_context_size_and_no_answered_pause(self):
        record = self._build({"store": store_text([rec("gate_failure")])}, None)
        assert_missing(self, record, ["context_tokens_max"])
        m = record["measures"]
        self.assertEqual(m["gate_failures"], 1)
        self.assertEqual(m["pause_minutes"], 0)
        self.assertIsNotNone(m["pause_minutes"])
        self.assertEqual(m["human_pauses"], 0)

    def test_a_phase_entered_twice_sums_its_stints(self):
        record = self._build({"store": phases("red", "green", "red", "green", "g2")}, None)
        self.assertEqual(record["measures"]["minutes_red"], 4.0)
        self.assertEqual(record["measures"]["minutes_green"], 4.0)

    def test_an_unknown_phase_has_no_key(self):
        record = self._build({"store": phases("red", "green", "custom", "g2")}, None)
        self.assertNotIn("minutes_custom", record["measures"])
        self.assertNotIn("minutes_custom", record["missing"])
        self.assertEqual(record["measures"]["minutes_green"], 2.0)  # it ends where custom begins



class LinkedSources(unittest.TestCase):
    """G2 security re-review: a trial file the agent replaced with a link is never read through."""

    def test_a_linked_source_is_missing(self):
        outside = tmpdir(self)
        for name, measures, target_text in (
                ("verifier/test-stdout.txt", ["tests_passed"], "\nRan 6 tests in 0.1s\n\nOK\n"),
                ("result.json", ["pass", "cost_usd", "tokens", "minutes"], json.dumps(RESULT)),
                ("agent/signals.jsonl", SIGNAL_MEASURES, store_text([rec("gate_failure")]))):
            with self.subTest(name):
                root = tmpdir(self)
                t = trial(root)
                target = outside / name.replace("/", "_")
                target.write_text(target_text)
                (t / name).unlink()
                (t / name).symlink_to(target)
                record = build(self, t, task(root))
                assert_missing(self, record, measures)
                self.assertIn("not a regular file", record["missing"][measures[0]])


    @unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid() != 0, "root reads a 0o000 file anyway")
    def test_an_unreadable_source_is_missing_with_its_reason(self):
        root = tmpdir(self)
        t = trial(root)
        os.chmod(t / "result.json", 0o000)
        self.addCleanup(os.chmod, t / "result.json", 0o644)
        record = build(self, t, task(root))
        assert_missing(self, record, ["pass"])
        self.assertIn("cannot be read", record["missing"]["pass"])



class ReviewFindings(unittest.TestCase):
    """Cross-family review of PR #123: inputs that made build raise or record a value compare refuses."""

    @unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid() != 0, "root reads a 0o000 file anyway")
    def test_an_unreadable_question_script_is_missing(self):  # F-03
        root = tmpdir(self)
        t = task(root)
        os.chmod(t / "human.toml", 0o000)
        self.addCleanup(os.chmod, t / "human.toml", 0o644)
        record = build(self, trial(root), t)
        assert_missing(self, record, ["expected_missed"])

    def test_a_non_finite_number_is_missing(self):  # F-04
        root = tmpdir(self)
        text = json.dumps(RESULT).replace('"cost_usd": 0.5', '"cost_usd": 1e999')
        self.assertIn("1e999", text)
        record = build(self, trial(root, result=text), task(root))
        assert_missing(self, record, ["cost_usd"])

    def test_an_oversized_count_in_the_verifier_summary_is_missing(self):  # F-05
        for stdout in ("\nRan " + "9" * 5000 + " tests in 0.1s\n\nOK\n",
                       "\nRan 6 tests in 0.1s\n\nFAILED (failures=" + "9" * 5000 + ")\n"):
            with self.subTest(stdout[:20]):
                root = tmpdir(self)
                record = build(self, trial(root, stdout=stdout), task(root))
                assert_missing(self, record, ["tests_passed"])


if __name__ == "__main__":
    unittest.main()
