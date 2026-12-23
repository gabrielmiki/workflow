"""WF-163 AC-04: one record per session (a repeat capture is refused: WF-170 AC-06)."""

import unittest

from run_capture_support import SKILL, Case, assistant, command, said

BASE = "2026-03-04-project-vision-pdemo"


class OneRecord(Case):
    def lines(self, sid="s-1", extra=()):
        return [command(SKILL, sid=sid), said("an answer", sid=sid), assistant({"input_tokens": 3, "output_tokens": 1}, sid=sid),
                *extra]

    def test_another_session_the_same_day_gets_its_own_folder_and_leaves_the_first(self):
        """@ac(WF-163:AC-04)"""
        first = self.capture_ok(self.transcript(self.lines(sid="sess-one-aaaa"), "a.jsonl"))
        before = {n: (first / n).read_bytes() for n in ("meta.json", "run.md")}
        done = self.capture(self.transcript(self.lines(sid="sess-two-bbbb"), "b.jsonl"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([p.name for p in self.folders()], sorted([BASE, f"{BASE}-sess-two"]))
        self.assertEqual({n: (first / n).read_bytes() for n in before}, before)
        self.assertEqual(self.meta(first)["session_id"], "sess-one-aaaa")

    def test_sessions_that_share_the_id_prefix_each_keep_their_own_folder(self):
        """@ac(WF-163:AC-04)"""
        sids = ("s-1", "abcdefgh-one", "abcdefgh-two")
        for sid in sids:
            self.capture_ok_among(self.transcript(self.lines(sid=sid, extra=[said(f"words of {sid}", sid=sid)]), f"{sid}.jsonl"))
        kept = {self.meta(f)["session_id"]: self.run_md(f) for f in self.folders()}
        self.assertEqual(sorted(kept), sorted(sids))
        for sid in sids:
            self.assertIn(f"words of {sid}", kept[sid])

    def capture_ok_among(self, transcript):
        done = self.capture(transcript)
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
