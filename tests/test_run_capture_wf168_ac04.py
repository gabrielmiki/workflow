"""WF-168 AC-04: the rows WF-163 left unpinned are pinned.

Every row is green before the change: they pin today's behaviour, and the RED of this AC is the killed mutant (row a
against ``git status --porcelain`` of the whole repository).
"""

import unittest

from run_capture_support import BEFORE, SKILL, Case, assistant, command, said

BASE = "2026-03-04-project-vision-pdemo"


class Unpinned(Case):
    def lines(self, sid="s-1", extra=()):
        return [command(SKILL, sid=sid), *extra, said("an answer", sid=sid),
                assistant({"input_tokens": 1, "output_tokens": 1}, sid=sid)]

    def test_row_a_an_edit_and_an_untracked_file_outside_the_skill_leave_it_clean(self):
        """@ac(WF-168:AC-04)"""
        readme = self.project / "README.md"
        readme.write_text("committed\n")
        self.commit_all(self.project, "readme", BEFORE)
        readme.write_text("edited, not committed\n")
        (self.project / "untracked.md").write_text("new\n")
        self.assertIs(self.meta(self.capture_ok(self.transcript(self.lines())))["dirty"], False)

    def test_row_b_an_owner_named_bare_outside_a_path_is_kept(self):
        """@ac(WF-168:AC-04)"""
        folder = self.capture_ok(self.transcript(self.lines(extra=[said("ask alice about it")])))
        self.assertIn("ask alice about it", self.run_md(folder))

    def test_row_c_a_relative_missing_transcript_is_named_as_typed_and_writes_nothing(self):
        """@ac(WF-168:AC-04)"""
        self.runs.mkdir()
        done = self.capture("missing.jsonl", cwd=self.tmp)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("run_capture: cannot read missing.jsonl:", done.stderr)
        self.assertNotIn(str(self.tmp), done.stderr)
        self.assertEqual(list(self.runs.iterdir()), [])

    def test_row_d_sessions_sharing_a_prefix_get_two_folders_and_a_repeat_is_refused(self):
        """@ac(WF-168:AC-04)"""
        one = self.transcript(self.lines(sid="abcdefgh-1"), "one.jsonl")
        two = self.transcript(self.lines(sid="abcdefgh-2"), "two.jsonl")
        for t in (one, two):
            done = self.capture(t)
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([p.name for p in self.folders()], [BASE, f"{BASE}-abcdefgh"])
        before = {f: {n: (f / n).read_bytes() for n in ("meta.json", "run.md")} for f in self.folders()}
        again = self.capture(two)
        self.assertEqual(again.returncode, 2, again.stderr)
        self.assertIn("already captured", again.stderr)
        self.assertIn(f"{BASE}-abcdefgh", again.stderr)
        self.assertEqual({f: {n: (f / n).read_bytes() for n in ("meta.json", "run.md")} for f in self.folders()}, before)


if __name__ == "__main__":
    unittest.main()
