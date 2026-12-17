"""WF-155 AC-02: a trial that stopped early is its own outcome, not a plain failed result."""

import copy
import unittest

from bench_record_support import EXPECTED, GONE, HARNESS, RESULT, SIGNAL_MEASURES, build, task, tmpdir, trial

REASON = "stopped without a question"
STOPPED = {"completed": False, "reason": REASON, "rounds": 0, "scripted": 0, "persona": 0, "answers": []}
# harness_trial writes capped and error on every model trial: null for an early stop
EARLY = {**HARNESS, "cycle_exit": 3, "human": STOPPED, "capped": None, "error": None}
KEPT = ("tests_passed", "cost_usd", "tokens", "minutes", "scripted", "persona", *SIGNAL_MEASURES)
COUNTER = {"n": 0}


def harness(human=None, **top):
    """The early stop's harness.json, with ``human`` changed in the keys given and ``top`` added."""
    out = copy.deepcopy(EARLY)
    out["human"] = {**out["human"], **(human or {})}
    out.update(top)
    return out


class TheOutcome(unittest.TestCase):
    def built(self, harness_json, result=None):
        root = tmpdir(self)
        COUNTER["n"] += 1
        folder = trial(root, name=f"trial{COUNTER['n']}", harness=harness_json, result=result)
        return build(self, folder, task(root))

    def test_a_trial_that_stopped_early_says_so(self):
        """@ac(WF-155:AC-02)"""
        rec = self.built(harness())
        self.assertIs(rec.get("early_stop"), True)
        for name in ("pass", "completed", "expected_missed"):
            with self.subTest(measure=name):
                self.assertIsNone(rec["measures"][name])
                self.assertEqual(rec["missing"].get(name), "stopped early")

    def test_what_was_read_is_kept(self):
        """@ac(WF-155:AC-02) the verifier ran, the cost was spent: only the outcome measures change"""
        rec = self.built(harness())
        self.assertIs(rec.get("early_stop"), True)
        for name in KEPT:
            with self.subTest(measure=name):
                want = {**EXPECTED, "scripted": 0, "persona": 0}[name]
                self.assertEqual(rec["measures"][name], want)

    def test_a_trial_that_did_not_stop_early_says_so_and_keeps_its_measures(self):
        """@ac(WF-155:AC-02)"""
        rec = self.built(copy.deepcopy(HARNESS))
        self.assertIn("early_stop", rec)
        self.assertIs(rec["early_stop"], False)
        for name in ("pass", "completed", "expected_missed"):
            self.assertEqual(rec["measures"][name], EXPECTED[name])


class NotEarly(unittest.TestCase):
    """Each row is close to the early stop and is not one: ``early_stop`` false, its measures as today."""

    def check(self, harness_json, result=None):
        root = tmpdir(self)
        folder = trial(root, harness=harness_json, result=result)
        rec = build(self, folder, task(root))
        self.assertIn("early_stop", rec)
        self.assertIs(rec["early_stop"], False)
        for name in ("pass", "completed", "expected_missed"):
            self.assertNotEqual(rec["missing"].get(name), "stopped early", name)
        return rec

    def test_one_round(self):
        """@ac(WF-155:AC-02)"""
        self.check(harness({"rounds": 1}))

    def test_rounds_that_are_not_the_integer_zero(self):
        """@ac(WF-155:AC-02)"""
        for rounds in (False, 0.0, "0"):
            with self.subTest(rounds=rounds):
                self.check(harness({"rounds": rounds}))

    def test_a_reason_with_text_after_it(self):
        """@ac(WF-155:AC-02)"""
        self.check(harness({"reason": f"{REASON}: x"}))

    def test_another_reason(self):
        """@ac(WF-155:AC-02)"""
        self.check(harness({"reason": "persona error: x"}))

    def test_a_trial_stopped_at_its_cap(self):
        """@ac(WF-155:AC-02)"""
        rec = self.check(harness(capped={"by": "cost", "limit": 8.0}))
        self.assertEqual(rec["capped"], "cost")

    def test_a_malformed_cap(self):
        """@ac(WF-155:AC-02) `capped()` reads it as no cap; it is still not the exact early-stop record"""
        self.check(harness(capped={"by": "x"}))

    def test_the_exact_record_with_no_result_json(self):
        """@ac(WF-155:AC-02) build never raises on a trial's content"""
        self.check(harness(), result=GONE)

    def test_a_trial_that_completed(self):
        """@ac(WF-155:AC-02)"""
        self.check(harness({"completed": True}))

    def test_a_trial_with_an_error(self):
        """@ac(WF-155:AC-02)"""
        self.check(harness(error="the provider failed"))

    def test_no_human_and_no_harness_json(self):
        """@ac(WF-155:AC-02)"""
        no_human = copy.deepcopy(EARLY)
        del no_human["human"]
        self.check(no_human)
        self.check(GONE)

    def test_a_harbor_exception(self):
        """@ac(WF-155:AC-02)"""
        result = copy.deepcopy(RESULT)
        result["exception_info"] = {"exception_type": "AgentTimeoutError", "exception_message": "timed out"}
        self.check(harness(), result=result)


if __name__ == "__main__":
    unittest.main()
