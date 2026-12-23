"""WF-163 AC-05: a transcript that cannot give a record writes nothing."""

import unittest

from run_capture_support import SKILL, Case, assistant, command, said


def stamped(lines, **fields):
    return [{**line, **fields} for line in lines]


class Refusal(Case):
    def rows(self):
        """Every way a transcript is refused, each as a function that writes it and returns its path."""
        (self.project / "x").mkdir(exist_ok=True)
        (self.project / ".claude" / "skills" / "real").mkdir(exist_ok=True)
        sid = "/../../x"
        binary = self.tmp / "binary.jsonl"
        binary.write_bytes(b"\xff\xfe\x00 not utf-8")
        return {
            "no command line": lambda: self.transcript([said("only words")]),
            "only built-in commands": lambda: self.transcript([command("model"), command("clear"), said("words")]),
            "a skill with no folder": lambda: self.transcript([command("no-such-skill"), said("words")]),
            "a transcript that does not exist": lambda: self.tmp / "missing.jsonl",
            "a transcript that is not text": lambda: binary,
            "a timestamp that climbs": lambda: self.transcript(stamped([command(SKILL), said("w")], timestamp="../../docs")),
            "a timestamp that is absolute": lambda: self.transcript(stamped([command(SKILL), said("w")], timestamp=f"{self.tmp}/elsewhere/")),
            "a skill name that climbs": lambda: self.transcript([command("real/../../../x"), said("w")]),
            "a skill name that is absolute": lambda: self.transcript([command(str(self.tmp)), said("w")]),
            "a session id that climbs": lambda: self.transcript([command(SKILL, sid=sid), said("w", sid=sid)]),
        }

    def outside(self):
        return sorted(item.name for item in self.tmp.iterdir())

    def refuse(self, transcript):
        done = self.capture(transcript)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(str(transcript), done.stderr)
        self.assertNotIn("changed after the run", done.stderr)

    def test_each_row_exits_2_names_the_transcript_and_writes_nothing_with_an_absent_runs_dir(self):
        """@ac(WF-163:AC-05)"""
        for label, build in self.rows().items():
            with self.subTest(label):
                transcript = build()
                before = self.outside()
                self.refuse(transcript)
                self.assertFalse(self.runs.exists())
                self.assertEqual(self.outside(), before)

    def test_each_row_leaves_an_existing_runs_dir_empty(self):
        """@ac(WF-163:AC-05)"""
        self.runs.mkdir()
        for label, build in self.rows().items():
            with self.subTest(label):
                transcript = build()
                before = self.outside()
                self.refuse(transcript)
                self.assertEqual(list(self.runs.rglob("*")), [])
                self.assertEqual(self.outside(), before)

    def test_a_malformed_line_among_valid_ones_is_skipped(self):
        """@ac(WF-163:AC-05)"""
        t = self.transcript([command(SKILL), "this is {not json", said("kept answer"), assistant({"input_tokens": 1, "output_tokens": 1})])
        self.assertIn("kept answer", self.run_md(self.capture_ok(t)))

    def test_a_line_whose_parts_are_not_objects_is_skipped(self):
        """@ac(WF-163:AC-05)"""
        odd = [{"type": "user", "message": None}, {"type": "user", "message": "text"}, {"type": "assistant", "message": None},
               {"type": "assistant", "message": {"usage": "none", "content": ["x", None, {"type": "tool_use", "name": "Write", "input": None}]}}]
        t = self.transcript([command(SKILL), *odd, said("kept answer"), assistant({"input_tokens": 2, "output_tokens": 3})])
        folder = self.capture_ok(t)
        self.assertIn("kept answer", self.run_md(folder))
        self.assertEqual(self.meta(folder)["input_tokens"], 2)


if __name__ == "__main__":
    unittest.main()
