"""WF-163 AC-05: a transcript that cannot give a record writes nothing."""

import unittest

from run_capture_support import SKILL, Case, assistant, command, said

ROWS = {
    "no command line": lambda: [said("only words")],
    "only built-in commands": lambda: [command("model"), command("clear"), said("words")],
    "a skill with no folder": lambda: [command("no-such-skill"), said("words")],
}


class Refusal(Case):
    def refuse(self, transcript):
        done = self.capture(transcript)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(str(transcript), done.stderr)

    def test_each_row_exits_2_names_the_transcript_and_leaves_an_absent_runs_dir_absent(self):
        """@ac(WF-163:AC-05)"""
        for label, build in ROWS.items():
            with self.subTest(label):
                self.refuse(self.transcript(build()))
                self.assertFalse(self.runs.exists())

    def test_each_row_leaves_an_existing_runs_dir_empty(self):
        """@ac(WF-163:AC-05)"""
        self.runs.mkdir()
        for label, build in ROWS.items():
            with self.subTest(label):
                self.refuse(self.transcript(build()))
                self.assertEqual(list(self.runs.iterdir()), [])

    def test_a_transcript_that_does_not_exist_exits_2_and_writes_nothing(self):
        """@ac(WF-163:AC-05)"""
        self.refuse(self.tmp / "missing.jsonl")
        self.assertFalse(self.runs.exists())

    def test_a_malformed_line_among_valid_ones_is_skipped(self):
        """@ac(WF-163:AC-05)"""
        t = self.transcript([command(SKILL), "this is {not json", said("kept answer"), assistant({"input_tokens": 1, "output_tokens": 1})])
        self.assertIn("kept answer", self.run_md(self.capture_ok(t)))


if __name__ == "__main__":
    unittest.main()
