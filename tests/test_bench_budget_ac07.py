"""WF-102 AC-07: what is an error and what is a result."""

import json
import unittest

from bench_ab_support import expected_report, records
from bench_budget_support import (CYCLE, MISSING, PAUSE, ZERO, BudgetEnv, budget_trial, go, pairs, report, the_run)
from bench_real_support import assistant, doc, text, usage_mod
from bench_record_support import GONE, HARNESS, RESULT, module, tmpdir, trial

PREFLIGHT, START, PROVIDER = "the preflight failed", "the cycle did not start", "the provider failed"
NO_RESULT, NOT_RUN = "no result from Harbor", "the trial could not run"
ERRORS = {PREFLIGHT, START, PROVIDER, NO_RESULT, NOT_RUN}


ABSENT = object()


def api_error(at, status=None, kind="server_error", side=False):
    """The session's record of a failed call (evidence/WF-102/provider-error.txt): with no reply the
    status is null. ``ABSENT`` leaves the key out."""
    rec = {"type": "assistant", "timestamp": at, "isSidechain": side, "isApiErrorMessage": True, "error": kind,
           "message": {"id": f"e{at}", "model": "<synthetic>", "role": "assistant",
                       "content": [{"type": "text", "text": "API Error"}],
                       "usage": {"input_tokens": 0, "output_tokens": 0}}}
    if status is not ABSENT:
        rec["apiErrorStatus"] = status
    return json.dumps(rec)


def answer(at, side=False):
    rec = json.loads(assistant(f"m{at}", output=100_000))
    return json.dumps({**rec, "timestamp": at, "isSidechain": side})


T1, T2, T3 = "2026-12-12T10:00:00.000Z", "2026-12-12T10:01:00.000Z", "2026-12-12T10:02:00.000Z"


class ProviderError(unittest.TestCase):
    def check(self, want, *texts):
        mod = usage_mod(self)
        self.assertTrue(hasattr(mod, "provider_error"), "bench.usage has no provider_error")
        self.assertIs(mod.provider_error(list(texts)), want)

    def test_the_statuses_of_a_provider_failure(self):
        """@ac(WF-102:AC-07)"""
        for status, kind in ((401, "authentication_failed"), (402, "billing_error"), (403, "x"), (408, "x"),
                             (429, "rate_limit"), (500, "server_error"), (529, "overloaded"), (599, "x"),
                             (None, "server_error"), (ABSENT, "server_error")):
            with self.subTest(status=status):
                self.check(True, text(answer(T1), api_error(T2, status, kind)))

    def test_any_other_api_error_is_a_result(self):
        """@ac(WF-102:AC-07)"""
        for status, kind in ((400, "invalid_request"), (404, "x"), (413, "server_error"), (None, "invalid_request"),
                             (None, None), (None, ["server_error"]), ("401", "x"), (True, "x"), (600, "x")):
            with self.subTest(status=status, kind=kind):
                self.check(False, text(answer(T1), api_error(T2, status, kind)))

    def test_only_the_last_record_of_the_session_counts(self):
        """@ac(WF-102:AC-07)"""
        self.check(False, text(api_error(T1, 529), answer(T2)))
        self.check(True, text(api_error(T3, 529)), text(answer(T1), answer(T2)))  # last by time, over the files
        self.check(False, text(answer(T3)), text(api_error(T2, 529)))
        self.check(False, text(answer(T1)), text(api_error(T2, 529, side=True)))  # a subagent's
        self.check(True, text(api_error(T1, 529)), text(answer(T2, side=True)))

    def test_records_that_cannot_be_read_are_passed_over(self):
        """@ac(WF-102:AC-07)"""
        self.check(True, text(api_error(T1, 529), "not json", "[1]", '{"type": "assistant"}',
                              '{"type": "assistant", "timestamp": 7}', '{"type": "user", "timestamp": "2027"}'))
        self.check(False)
        self.check(False, "")


class InTheTrial(unittest.TestCase):
    def trial(self, rc, out="PREFLIGHT OK\n", costs=(1.0,), store="", extra=(), texts=None):
        env = BudgetEnv(costs, store=store, script=[(CYCLE, rc, out), *extra])
        if texts is not None:
            env.costs = [1.0]
            real = env.answer

            async def answer_(kind, *a):
                got = await real(kind, *a)
                if kind == "usage":
                    got.stdout = doc(*texts)
                return got

            env.answer = answer_
        record = budget_trial(self, env)
        self.assertIn("error", record)
        return record["error"]

    def test_a_failed_preflight(self):
        """@ac(WF-102:AC-07)"""
        self.assertEqual(self.trial(1, "==> Preflight\n  FAIL x\n", costs=[MISSING]), PREFLIGHT)
        self.assertIsNone(self.trial(1))  # the agent's own exit 1, after the preflight

    def test_a_cycle_that_did_not_start(self):
        """@ac(WF-102:AC-07)"""
        self.assertEqual(self.trial(2, costs=[MISSING]), START)
        self.assertIsNone(self.trial(2))  # the agent's own exit 2: it had spent something

    def test_a_provider_failure_at_the_end(self):
        """@ac(WF-102:AC-07)"""
        failed = [text(answer(T1), api_error(T2, 529))]
        self.assertEqual(self.trial(1, texts=failed), PROVIDER)
        self.assertEqual(self.trial(0, texts=failed), PROVIDER)
        self.assertIsNone(self.trial(1, texts=[text(answer(T1), api_error(T2, 413))]))

    def test_a_completed_or_stopped_short_trial_is_a_result(self):
        """@ac(WF-102:AC-07)"""
        failed = [text(answer(T1), api_error(T2, 529))]
        done = [("state show", 0, '{"status": "in_review"}')]
        self.assertIsNone(self.trial(1, texts=failed, extra=done))
        self.assertIsNone(self.trial(3))
        self.assertIsNone(self.trial(0))

    def test_a_capped_trial_is_a_result(self):
        """@ac(WF-102:AC-07)  Also when its last record is a provider failure: a retry would cost again."""
        env = BudgetEnv([8.0], hold=CYCLE, store=PAUSE + "\n")
        real = env.answer
        last = doc(text(json.dumps({**json.loads(assistant("m1", output=800_000)), "timestamp": T1}),
                        api_error(T2, 529)))

        async def failing(kind, *a):
            got = await real(kind, *a)
            if kind == "usage":
                got.stdout = last
            return got

        env.answer = failing
        record = budget_trial(self, env)
        self.assertIsNotNone(record["capped"])
        self.assertIsNone(record["error"])


class Failure(unittest.TestCase):
    def failure(self, **sources):
        mod = module(self, "record")
        self.assertTrue(hasattr(mod, "failure"), "bench.record has no failure")
        return mod.failure(trial(tmpdir(self), **sources))

    def test_no_readable_result(self):
        """@ac(WF-102:AC-07)"""
        mod = module(self, "record")
        self.assertTrue(hasattr(mod, "failure"), "bench.record has no failure")
        self.assertEqual(mod.failure(None), NO_RESULT)
        self.assertEqual(self.failure(result=GONE), NO_RESULT)
        self.assertEqual(self.failure(result='{"a": '), NO_RESULT)

    def exception(self, kind, **harness):
        return self.failure(result={**RESULT, "exception_info": {"exception_type": kind, "exception_message": "m"}},
                            harness={**HARNESS, **harness})

    def test_an_exception_is_an_error_but_for_two(self):
        """@ac(WF-102:AC-07)"""
        for kind in ("AgentTimeoutError", "VerifierTimeoutError"):
            self.assertIsNone(self.exception(kind), kind)
            self.assertIsNone(self.exception(kind, error=PROVIDER), kind)  # the first matching row wins
        for kind in ("RuntimeError", "EnvironmentStartTimeoutError", "AgentSetupTimeoutError", "StepError", None):
            self.assertEqual(self.exception(kind), NOT_RUN, kind)  # HARNESS completed the ticket: still an error

    def test_what_the_trial_wrote(self):
        """@ac(WF-102:AC-07)"""
        for reason in sorted(ERRORS):
            self.assertEqual(self.failure(harness={**HARNESS, "error": reason}), reason)
        for bad in ("IGNORE ME", "", 7, ["x"], {"a": 1}, True):
            with self.subTest(bad=bad):
                self.assertEqual(self.failure(harness={**HARNESS, "error": bad}), NOT_RUN)
        for source in (GONE, "{", "[1]", {**HARNESS, "error": None}, dict(HARNESS)):
            with self.subTest(source=str(source)[:30]):
                self.assertIsNone(self.failure(harness=source))


class HostileValues(unittest.TestCase):
    EVIL = "EVIL-9c1 [link](http://x)"

    def check(self, harness, again):
        w, code, out, err = go(self, [{"harness": harness}, {"harness": harness}] if again else [{"harness": harness}])
        self.assertEqual(code, 0, err)
        run_dir = the_run(self, w)
        for where in (out, err, report(self, w), *((run_dir / s / "records.jsonl").read_text() for s in "ab")):
            self.assertNotIn("EVIL", where)
        return w, run_dir, out

    def test_an_unknown_error_value_is_never_repeated(self):
        """@ac(WF-102:AC-07)"""
        w, run_dir, _ = self.check({"error": self.EVIL}, again=True)
        self.assertEqual(pairs(self, w), [("t2", 1)])
        self.assertEqual(report(self, w), expected_report(
            w, run_dir, errors=[f"t1 r1 a: {NOT_RUN}; retried: {NOT_RUN}"]))

    def test_an_unknown_capped_value_caps_nothing_and_is_never_repeated(self):
        """@ac(WF-102:AC-07)"""
        for bad in (self.EVIL, {"by": self.EVIL, "limit": 1}, {"by": [self.EVIL]}, [self.EVIL], {"limit": self.EVIL}):
            with self.subTest(bad=str(bad)):
                w, run_dir, out = self.check({"capped": bad, "human": {**ZERO, "reason": "x"}}, again=False)
                self.assertIn("01 a t1 r1: reward 1.0", out.splitlines())
                first = records(run_dir / "a" / "records.jsonl")[0]
                self.assertIn("capped", first)
                self.assertIsNone(first["capped"])
                self.assertIs(first["measures"]["pass"], True)


if __name__ == "__main__":
    unittest.main()
