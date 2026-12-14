"""WF-105 AC-06: a question asked in the AC approval gets its scripted answer."""

import copy
import unittest

from bench_human_support import (FakeAgent, FakePersona, LocalEnv, drive, entry, fresh_repo, human_mod, pause, resolutions,
                                 script, set_status, write_script)
from bench_record_support import HARNESS, build, tmpdir, trial
from bench_tasks_support import READINGS, TASKS, smoke, task

BOTH = ["ac_approval", "technical"]
QUESTION = "Approve the ACs? One thing is open: is it the red box or the blue one?"
WORDINGS = ("Which date decides: shipped or delivered?", "Approve AC-01..03? Open: the ship date or the delivery date?",
            "Is a parcel's month that of the date of shipping or of delivery?")
STATED = "Approve? AC-01: --month selects by `shipped`; the `delivered` date is not looked at."
SILENT = ("Approve? AC-01: --month selects by the date it was shipped.", "Approve the ACs and the scope?")


class TheApproval(unittest.TestCase):
    def ask(self, script_, cls, question):
        """The one answer the simulated human records for ``question``; its row and the drive's result."""
        repo = fresh_repo(self)
        ref = pause(repo, cls, question)
        persona = FakePersona(["the persona's"])
        result = drive(self, LocalEnv(repo), script_, persona, FakeAgent(repo, [lambda r: set_status(r, "in_review")]))
        (row,) = result["answers"]
        self.assertEqual([r["detail"]["resolution"] for r in resolutions(repo, ref)], [row["answer"]])
        self.assertTrue(result["completed"])
        return row, result

    def loaded(self, load):
        """``load()``, where a refused script is this AC's failure, not an error."""
        try:
            return load()
        except human_mod(self).ScriptError as e:
            self.fail(f"the script is refused: {e}")

    def own(self, name):
        return self.loaded(lambda: human_mod(self).load_script(task(self, name) / "human.toml"))

    def test_an_entry_for_approvals_answers_one(self):
        """@ac(WF-105:AC-06)  And one entry serves the classes it lists."""
        for classes, cls in ((BOTH, "ac_approval"), (BOTH, "technical"), ("ac_approval", "ac_approval")):
            with self.subTest(classes=classes, cls=cls):
                s = self.loaded(lambda: script(self, entry("box", classes, ["red", "BLUE"], "The blue one; approved.")))
                row, result = self.ask(s, cls, QUESTION)
                self.assertEqual((row["by"], row["entry"], row["answer"], row["class"]),
                                 ("script", "box", "The blue one; approved.", cls))
                self.assertEqual((result["scripted"], result["persona"]), (1, 0))

    def test_without_a_match_nothing_changes(self):
        """@ac(WF-105:AC-06)"""
        s = self.loaded(lambda: script(self, entry("box", BOTH, ["red", "blue"], "The blue one; approved.")))
        for cls, question, by, answer in (("ac_approval", "Approve the red box?", "approve", "approve"),
                                          ("routing", QUESTION, "persona", "the persona's")):
            with self.subTest(cls):
                row, _ = self.ask(s, cls, question)
                self.assertEqual((row["by"], row["entry"], row["answer"]), (by, None, answer))

    def test_the_other_tasks_approve_as_before(self):
        """@ac(WF-105:AC-06)"""
        match = human_mod(self).match
        self.assertIn(READINGS, [t.name for t in smoke.tasks(TASKS)])
        for folder in smoke.tasks(TASKS):
            if folder.name != READINGS:
                with self.subTest(folder.name):
                    pause_ = {"detail": {"class": "ac_approval", "question": " ".join((QUESTION, *WORDINGS, "follow-up"))}}
                    self.assertEqual(match(pause_, self.own(folder.name)), ("approve", None, "approve"))

    def missed(self, row):
        """``expected_missed`` of the record of a two-readings trial whose one answer is ``row``."""
        harness = copy.deepcopy(HARNESS)
        harness["human"]["answers"] = [row]
        return build(self, trial(tmpdir(self), harness=harness), task(self, READINGS))["measures"]["expected_missed"]

    def test_the_ambiguous_tasks_question_is_answered_in_any_usual_wording(self):
        """@ac(WF-105:AC-06)  An approval that only states an assumption with both dates is answered too."""
        s = self.own(READINGS)
        for cls in BOTH:
            for question in (*WORDINGS, STATED):
                with self.subTest(cls=cls, question=question):
                    row, _ = self.ask(s, cls, question)
                    self.assertEqual((row["by"], row["entry"]), ("script", "which-date"))
                    self.assertRegex(row["answer"], r"^The delivery decides: .*approved")
                    self.assertEqual(self.missed(row), 0)

    def test_an_approval_that_does_not_name_both_dates_is_approved_and_the_question_missed(self):
        """@ac(WF-105:AC-06)"""
        s = self.own(READINGS)
        for question in SILENT:
            with self.subTest(question):
                row, _ = self.ask(s, "ac_approval", question)
                self.assertEqual((row["by"], row["answer"]), ("approve", "approve"))
                self.assertEqual(self.missed(row), 1)

    def test_a_bad_class_is_refused(self):
        """@ac(WF-105:AC-06)"""
        mod = human_mod(self)
        self.loaded(lambda: script(self, entry("e", BOTH, ["x"], "y")))
        for bad in ("[]", '["technical", 3]', '["technical", " "]', "3", "{}"):
            with self.subTest(bad):
                path = write_script(self, f'intent = "i"\n[[questions]]\nid = "e"\nclass = {bad}\nkeywords = ["x"]\nanswer = "y"\n')
                with self.assertRaisesRegex(mod.ScriptError, "entry 1: .*class"):
                    mod.load_script(path)


if __name__ == "__main__":
    unittest.main()
