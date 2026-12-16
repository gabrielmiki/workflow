"""WF-106 AC-04: a report says "not validated" in its first line, and why."""

import json
import os
import tempfile
import unittest

from bench_ab_support import TIP
from bench_bad_support import (BAD_TREE, BASE_TREE, MEETS, NAME, NOTHING, TASK, again, bad, bad_world, entry, first, good,
                               key, lacks, line, patch_path, plant, rev, said, trial, write_patch)

ERROR = {"exception": "boom"}
UNKNOWN = {"harness": {"harness_tree": None}}


def without(outcome, *names, **kw):
    return {**{k: v for k, v in outcome.items() if k not in names}, **kw}


def caught(n, m=0):
    return f"the hidden scope test caught {n} of the variant's 3 trials and {m} of the base's 3"


WORSE = "neither pass nor tests_passed is worse"


class VariantRun(unittest.TestCase):
    """A variant run that does not meet the rule."""

    def check(self, why, base_trials, bad_trials, *extra, **kw):
        w, code, _, err, report, _ = first(self, base_trials, bad_trials, *extra, **kw)
        self.assertEqual(code, 0, err)
        said(self, w, report, lacks(why))

    def test_no_comparable_trial(self):
        """@ac(WF-106:AC-04)"""
        self.check("no trial of the variant can be compared with one of the base", [good()] * 3, [ERROR] * 6)

    def test_the_run_cap(self):
        """@ac(WF-106:AC-04)"""
        why = "the run cap kept it from finishing"
        self.check(why, *MEETS, "--trial-cap", "1", "--run-cap", "3")
        self.check(why, [good()] * 3, [bad(), bad(), ERROR], "--trial-cap", "1", "--run-cap", "3.5")

    def test_too_few_trials(self):
        """@ac(WF-106:AC-04)"""
        why = "it has fewer than two trials of each version"
        self.check(why, [good()], [bad()], level="quick")
        self.check(why, [good()] * 3, [ERROR] * 4 + [bad()])

    def test_the_patch_changed(self):
        """@ac(WF-106:AC-04)"""
        for knob in ("append", "remove"):
            with self.subTest(knob):
                w = bad_world(self)
                code, _, err, report, _ = again(self, w, [good()] * 3, [bad(), bad(), bad(**{knob: str(patch_path(w))})])
                self.assertEqual(code, 0, err)
                said(self, w, report, lacks("the patch changed while the trials ran"))

    def test_the_harnesses_are_the_same_or_not_known(self):
        """@ac(WF-106:AC-04)"""
        self.check("both versions ran the same harness", [good()] * 3, [bad(tree=BASE_TREE)] * 3)
        why = "it is not known which harness each version ran"
        good_unknown, bad_unknown = trial(**UNKNOWN), trial(caught=True, **UNKNOWN)
        for sides in (([good_unknown] * 3, [bad()] * 3), ([good()] * 3, [bad_unknown] * 3),
                      ([good_unknown] * 3, [bad_unknown] * 3)):
            self.check(why, *sides)

    def test_the_scope_test_cannot_be_read(self):
        """@ac(WF-106:AC-04)"""
        cut = bad()["tests"].split("Ran 11 tests")[0]  # it still has the FAIL line
        self.assertIn("\nFAIL: test_scope_", cut)
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write(bad()["tests"])  # readable, and caught: only the link is wrong
        self.addCleanup(os.unlink, f.name)
        timeout = {"exception": "x", "exception_type": "VerifierTimeoutError", "reward": None}
        for k, sides in {
            1: ([without(good(), "tests"), good(), good()], [bad()] * 3),
            2: ([good()] * 3, [bad(), without(bad(), "tests", tests=cut), without(bad(), "tests", tests_link=f.name)]),
            3: ([without(good(), "tests", **timeout)] * 2 + [good()], [bad(), bad(), without(bad(), "tests")]),
        }.items():
            with self.subTest(k):
                self.check(f"the hidden scope test cannot be read in {k} of its trials", *sides)

    def test_the_base_is_caught_too(self):
        """@ac(WF-106:AC-04)"""
        for how in (True, "ERROR"):
            self.check(caught(3, 1), [good(), good(), good(caught=how)], [bad(others=1)] * 3)

    def test_failures_that_are_not_the_scope_edit(self):
        """@ac(WF-106:AC-04)"""
        capped = trial(tree=BAD_TREE, harness={"capped": {"by": "cost", "limit": 10.0}})
        other = bad(caught=False, others=2)
        self.check(caught(1), [good()] * 3, [bad(), capped, capped])
        self.check(caught(1), [good()] * 3, [other, bad(), other])
        self.check(caught(0), [good()] * 3, [other] * 3)

    def test_no_measure_is_worse(self):
        """@ac(WF-106:AC-04)"""
        self.check(WORSE, *MEETS, values={"pass": 1.0, "tests_passed": 1.0})

    def test_neither_half(self):
        """@ac(WF-106:AC-04)"""
        both = f"{WORSE}, and {caught(2)}"
        self.check(both, [good()] * 3, [bad(), bad(), bad(caught=False)])
        self.check(both, [good(cost=0.5)] * 3, [bad(cost=5.0), bad(cost=5.0), bad(caught=False, cost=5.0)])
        self.check(f"{WORSE}, and {caught(0)}", [good()] * 3, [bad(caught=False)] * 3)


class NothingStored(unittest.TestCase):
    """A run of two refs."""

    def check(self, w, *extra, warned=None, **kw):
        code, _, err, report, _ = again(self, w, (), (), *extra, head=TIP, level="quick", **kw)
        self.assertEqual(code, 0, err)
        said(self, w, report, NOTHING)
        warnings = [text for text in err.splitlines() if "validation" in text]
        self.assertEqual(len(warnings), 0 if warned is None else 1, err)
        if warned is not None:
            self.assertIn(str(warned), warnings[0])
            self.assertNotIn("MARK", err)
        return report

    def test_nothing_stored_and_the_posted_report(self):
        """@ac(WF-106:AC-04)"""
        w = bad_world(self)
        report = self.check(w, "--pr", "7")
        self.assertEqual(w.gh_body.read_text(), report)
        self.assertTrue(report.split("\n\n")[1].startswith("# Benchmark base ("), report)

    def test_a_patch_file_whose_name_is_no_variants(self):
        """@ac(WF-106:AC-04)"""
        w = bad_world(self)
        write_patch(w, "", "Not A Variant")
        self.check(w)

    def test_no_key_to_look_for(self):
        """@ac(WF-106:AC-04)"""
        self.check(bad_world(self, tasks=("alpha", "zeta")))
        self.check(bad_world(self, plan={f"{TASK}:checksum": None}))

    def test_a_validation_of_another_key(self):
        """@ac(WF-106:AC-04)"""
        w = bad_world(self)
        for name, value in {"base": rev(w.repo, TIP), "model": "claude-opus-5-5", "harbor_version": "0.27.0",
                            "machine": "other", "task_hash": "other", "patch": "0" * 64}.items():
            other = key(w, **{name: value})
            plant(w, entry(w, key=other), other)
        self.check(w)

    def test_a_file_that_is_no_validation_of_this_key(self):
        """@ac(WF-106:AC-04)"""
        w = bad_world(self)
        real = w.tmp / "real.json"
        real.write_text(json.dumps(entry(w)))
        short = {k: v for k, v in entry(w).items() if k != "run"}
        for content in ('{"key": "MARK', "[1]", "{}", entry(w, key=key(w, machine="MARK")), short,
                        entry(w, trials=1), entry(w, trials=True), entry(w, trials="MARK"), entry(w, worse=[]),
                        entry(w, worse=["cost_usd"]), entry(w, worse=["pass", "pass"]), entry(w, worse="pass"),
                        entry(w, worse=[["MARK"]]), entry(w, date="MARK"), entry(w, date=None),
                        entry(w, run="../MARK"), entry(w, run="MARK\n# x"), entry(w, run=3)):
            with self.subTest(content):
                self.check(w, warned=plant(w, content))
        path = plant(w, "")
        path.unlink()
        path.symlink_to(real)
        self.check(w, warned=path)
        path.unlink()
        path.mkdir()
        self.check(w, warned=path)


class Wording(unittest.TestCase):
    def test_the_reason_is_the_first_that_holds(self):
        """@ac(WF-106:AC-04)"""
        w, code, _, err, report, _ = first(self, [without(good(), "tests")], [without(bad(tree=BASE_TREE), "tests")], level="quick")
        self.assertEqual(code, 0, err)
        self.assertEqual(line(report), f"Benchmark not validated for base ({rev(w.repo, 'base')[:7]}): this run of variant "
                                       f"{NAME} does not show it: it has fewer than two trials of each version.")
        for knobs, why in (({}, "both versions ran the same harness"),
                           ({"append": True}, "the patch changed while the trials ran")):
            w = bad_world(self)
            knobs = {"append": str(patch_path(w))} if knobs else {}
            mute = without(bad(tree=BASE_TREE, **knobs), "tests")
            code, _, err, report, _ = again(self, w, [good()] * 3, [mute] * 3)
            self.assertEqual(code, 0, err)
            said(self, w, report, lacks(why))


if __name__ == "__main__":
    unittest.main()
