"""WF-167 AC-02: each section of the feedback log becomes a run record."""

import unittest

from run_backfill_support import Case, capture_keys

LOG = (
    "# Feedback log\n"
    "\n"
    "Preamble, not imported.\n"
    "\n"
    "## alpha, first try, again (2026-03-01)\n"
    "\n"
    "The plan was clear.\n"
    "\n"
    "## beta, second try (2026-03-02)\n"
    "\n"
    "Slow, again.\n"
)


class LogImport(Case):
    def test_each_section_is_one_record_with_its_own_meta(self):
        """@ac(WF-167:AC-02)"""
        printed = self.run_ok("log", self.log_file(LOG), "--project", "pilot")
        alpha, beta = self.runs / "2026-03-01-alpha-pilot", self.runs / "2026-03-02-beta-pilot"
        self.assertEqual(printed, [alpha, beta])
        self.assertEqual(self.records(), [alpha.name, beta.name])
        for folder, skill, date, what in ((alpha, "alpha", "2026-03-01", "first try, again"),
                                          (beta, "beta", "2026-03-02", "second try")):
            with self.subTest(folder=folder.name):
                meta = self.meta(folder)
                self.assertEqual(meta, self.expected_meta(session_id=None, skill=skill, project="pilot", date=date,
                                                          what=what, source="log"))
                self.assertEqual(set(meta), capture_keys() | {"what", "source"})
        self.assertEqual(self.feedback(alpha), [("FB-01", "note", [], b"The plan was clear.")])
        self.assertEqual(self.feedback(beta), [("FB-01", "note", [], b"Slow, again.")])
        for path in self.runs.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"Preamble", path.read_bytes(), path)

    def test_a_log_with_crlf_line_ends_imports_the_same_records(self):
        """@ac(WF-167:AC-02) (review F-04)"""
        printed = self.run_ok("log", self.log_file(LOG.replace("\n", "\r\n")), "--project", "pilot")
        alpha, beta = self.runs / "2026-03-01-alpha-pilot", self.runs / "2026-03-02-beta-pilot"
        self.assertEqual(printed, [alpha, beta])
        self.assertEqual(self.meta(alpha)["what"], "first try, again")
        self.assertEqual(self.feedback(alpha), [("FB-01", "note", [], b"The plan was clear.")])
        self.assertEqual(self.feedback(beta), [("FB-01", "note", [], b"Slow, again.")])


if __name__ == "__main__":
    unittest.main()
