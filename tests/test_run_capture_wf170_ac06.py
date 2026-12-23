"""WF-170 AC-06: a session already captured is never captured again."""

import unittest

from run_capture_support import SKILL, Case, assistant, command, said, set_back, skill_folder

FILES = ("meta.json", "run.md")


class Once(Case):
    def setUp(self):
        super().setUp()
        self.t = self.transcript(self.lines())
        self.first = self.capture_ok(self.t)
        self.before = {name: (self.first / name).read_bytes() for name in FILES}

    def lines(self, sid="s-1", extra=()):
        return [command(SKILL, sid=sid), said("an answer", sid=sid), assistant({"input_tokens": 1, "output_tokens": 1}, sid=sid),
                *extra]

    def repeat_refused(self, transcript, **kw):
        done = self.capture(transcript, **kw)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(str(transcript), done.stderr)
        self.assertIn("already captured", done.stderr)
        self.assertEqual(self.only_record(), self.first)
        self.assertEqual({name: (self.first / name).read_bytes() for name in FILES}, self.before)
        return done

    def test_the_same_transcript_again_is_refused(self):
        """@ac(WF-170:AC-06)"""
        self.repeat_refused(self.t)

    def test_the_same_session_with_more_lines_is_refused(self):
        """@ac(WF-170:AC-06)"""
        self.repeat_refused(self.transcript(self.lines(extra=[said("a later answer")]), "later.jsonl"))

    def test_after_a_skill_edit_it_says_already_captured_not_changed(self):
        """@ac(WF-170:AC-06)"""
        (self.skill_dir / "SKILL.md").write_text("# edited after the run\n")
        done = self.repeat_refused(self.t)
        self.assertNotIn("changed after the run", done.stderr)

    def test_a_subfolder_project_with_another_folder_name_is_refused(self):
        """@ac(WF-170:AC-06)"""
        sub = self.project / "sub"
        set_back(skill_folder(sub))
        self.repeat_refused(self.t, project=sub)

    def test_another_session_of_the_same_day_and_skill_is_captured_in_its_own_folder(self):
        """@ac(WF-170:AC-06)"""
        done = self.capture(self.transcript(self.lines(sid="s-2"), "other.jsonl"))
        self.assertEqual(done.returncode, 0, done.stderr)
        sessions = {self.meta(folder)["session_id"]: folder for folder in self.folders()}
        self.assertEqual(sorted(sessions), ["s-1", "s-2"])
        self.assertEqual(sessions["s-1"], self.first)
        self.assertEqual({name: (self.first / name).read_bytes() for name in FILES}, self.before)

    def test_an_unreadable_meta_json_in_the_runs_dir_does_not_block_another_session(self):
        """@ac(WF-170:AC-06)"""
        for name, text in (("not-json", "{not json"), ("not-an-object", "[1]")):
            (self.runs / name).mkdir()
            (self.runs / name / "meta.json").write_text(text)
        done = self.capture(self.transcript(self.lines(sid="s-2"), "other.jsonl"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.repeat_refused_among(self.t)

    def repeat_refused_among(self, transcript):
        done = self.capture(transcript)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("already captured", done.stderr)


if __name__ == "__main__":
    unittest.main()
