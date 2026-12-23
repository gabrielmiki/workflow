"""WF-168 AC-01: a date written with non-ASCII digits is refused.

The command-line row is green before the change (``datetime.fromisoformat`` already rejects such a stamp); the pin on
``run_capture.DATE``, loaded from its file, is what tells the ASCII pattern from ``\\d``.
"""

import importlib.util
import unittest

from run_capture_support import SCRIPT, SKILL, Case, assistant, command, said

ARABIC = "٢٠٢٦-٠٣-٠٤"  # 2026-03-04 in Arabic-Indic digits


def stamped(lines, ts):
    return [{**line, "timestamp": ts} for line in lines]


def loaded():
    spec = importlib.util.spec_from_file_location("run_capture_wf168", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NonAsciiDigits(Case):
    def test_a_transcript_dated_only_in_arabic_indic_digits_exits_2_and_writes_nothing(self):
        """@ac(WF-168:AC-01)"""
        lines = stamped([command(SKILL), said("an answer"), assistant({"input_tokens": 1, "output_tokens": 1})],
                        f"{ARABIC}T23:30:00Z")
        t = self.transcript(lines)
        done = self.capture(t)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(str(t), done.stderr)
        self.assertFalse(self.runs.exists())

    def test_date_matches_only_ascii_digits(self):
        """@ac(WF-168:AC-01)"""
        date = loaded().DATE
        self.assertIsNone(date.fullmatch(ARABIC))
        self.assertIsNotNone(date.fullmatch("2026-03-04"))


if __name__ == "__main__":
    unittest.main()
