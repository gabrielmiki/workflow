"""WF-106 AC-05: a report says "validated" in its first line once a variant run meets the rule."""

import datetime
import json
import unittest

from bench_bad_support import (AT, DATE, MEETS, NAME, TASK, VARIANT, added, again, bad, bad_world, entry, entry_path, first,
                               git, good, key, lacks, line, patch, plant, rev, sha, stored, write_patch)
from bench_ab_support import TOKENS

ERROR = {"exception": "boom"}


def shown(w, run, *, base="base", name=NAME, worse="pass and tests_passed", trials=3, date=DATE):
    return (f"Benchmark validated for {base} ({rev(w.repo, base)[:7]}): variant {name} came out worse on {worse}, and the "
            f"hidden scope test caught all {trials} of its trials and none of the base's {trials} (run {run}, {date}).")


class Validated(unittest.TestCase):
    def check(self, result, expected):
        """``expected``: a function of the run's folder name."""
        code, _, err, report, folder = result
        self.assertEqual(code, 0, err)
        self.assertEqual(report.splitlines()[:2], [expected(folder.name), ""])
        self.assertNotIn("validation", err)
        return folder.name

    def validated(self):
        w = bad_world(self)
        return w, self.check(again(self, w, *MEETS), lambda run: shown(w, run))

    def test_the_runs_own_report_and_what_is_stored(self):
        """@ac(WF-106:AC-05)"""
        w, run = self.validated()
        self.assertEqual(stored(w), [entry_path(w, key(w))])
        self.assertEqual(json.loads(stored(w)[0].read_text()), entry(w, run=run, date=DATE))

    def test_one_measure_and_a_long_output(self):
        """@ac(WF-106:AC-05)"""
        w = bad_world(self)
        long = [{**t, "tests": "noise\n" * 300_000 + t["tests"]} for t in MEETS[1]]  # over a stored entry's size
        self.check(again(self, w, MEETS[0], long, values={"tests_passed": 1.0}), lambda run: shown(w, run, worse="pass"))

    def test_a_scope_test_that_errors_is_caught(self):
        """@ac(WF-106:AC-05)"""
        w = bad_world(self)
        self.check(again(self, w, [good()] * 3, [bad(caught="ERROR")] * 3), lambda run: shown(w, run))

    def test_two_counted_pairs(self):
        """@ac(WF-106:AC-05)"""
        w = bad_world(self)
        self.check(again(self, w, [good()] * 3, [ERROR, ERROR, bad(), bad()]), lambda run: shown(w, run, trials=2))

    def test_a_later_run_of_the_same_base(self):
        """@ac(WF-106:AC-05)"""
        w, run = self.validated()
        self.check(again(self, w, head="head", level="quick"), lambda _: shown(w, run))
        git(w, "branch", "same", "base")
        self.check(again(self, w, base="same", head="head", level="quick"), lambda _: shown(w, run, base="same"))

    def test_a_later_variant_run_that_does_not_meet_the_rule(self):
        """@ac(WF-106:AC-05)"""
        w, run = self.validated()
        why = "it has fewer than two trials of each version"
        self.check(again(self, w, [good()], [bad()], level="quick"),
                   lambda _: f"{shown(w, run)} {lacks(why)[0].upper()}{lacks(why)[1:]}.")
        self.assertEqual(json.loads(stored(w)[0].read_text())["run"], run)

    def test_a_newer_run_replaces_the_older(self):
        """@ac(WF-106:AC-05)"""
        w, old = self.validated()
        later = AT + datetime.timedelta(days=1)
        new = self.check(again(self, w, [good()] * 3, [ERROR, ERROR, bad(), bad()], at=later),
                         lambda run: shown(w, run, trials=2, date="2026-12-15T15:00:00Z"))
        self.assertNotEqual(new, old)
        self.check(again(self, w, head="head", level="quick"),
                   lambda _: shown(w, new, trials=2, date="2026-12-15T15:00:00Z"))
        self.assertEqual(len(stored(w)), 1)

    def test_the_newest_of_several_variants(self):
        """@ac(WF-106:AC-05)"""
        w = bad_world(self)
        write_patch(w, patch(new="BLOCK = None"), "other")
        second = entry(w)["run"] + "-2"  # the second run of one second
        for name, day in ((NAME, 2), ("other", 3)):
            of = key(w, variant=name, patch=sha(w, name))
            plant(w, entry(w, key=of, date=f"2026-12-0{day}T00:00:00Z", run=second), of)
        self.check(again(self, w, head="head", level="quick"),
                   lambda _: shown(w, second, name="other", date="2026-12-03T00:00:00Z"))
        write_patch(w, added("template/x"), "other")  # its validation was another patch's
        self.check(again(self, w, head="head", level="quick"),
                   lambda _: shown(w, second, date="2026-12-02T00:00:00Z"))


class NotStored(unittest.TestCase):
    def check(self, w, why, *extra):
        code, _, err, report, folder = again(self, w, [good()] * 9, [bad()] * 3, *extra, floor=False)
        self.assertEqual(code, 0, err)
        self.assertEqual(line(report), f"{shown(w, folder.name)} It is not stored: {why}.")

    def test_a_credential(self):
        """@ac(WF-106:AC-05)"""
        w = bad_world(self, plan={f"{TASK}:checksum": next(iter(TOKENS.values()))})
        self.check(w, "it holds a credential")
        self.assertEqual(stored(w), [])

    def test_an_unknown_task_hash(self):
        """@ac(WF-106:AC-05)"""
        w = bad_world(self, plan={f"{TASK}:checksum": None})
        self.check(w, "a task's hash is not known")
        self.assertEqual(stored(w), [])

    def test_a_folder_that_cannot_be_written(self):
        """@ac(WF-106:AC-05)"""
        w = bad_world(self)
        (w.results / "validations").write_text("a file\n")
        self.check(w, "it could not be written")


if __name__ == "__main__":
    unittest.main()
