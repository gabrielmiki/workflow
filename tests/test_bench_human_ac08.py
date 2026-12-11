"""WF-99 AC-08: a run that keeps asking ends at the round cap.  @ac(WF-99:AC-08)"""

import json
import unittest

from bench_human_support import (STORE, FakeAgent, FakePersona, LocalEnv, drive, entry, fresh_repo, noise,
                                 pause, resolutions, script, set_status, store)

ROUTING = entry("e1", "routing", ["follow-up"], "A: confirm as routed")


def scripted(repo):
    pause(repo, "routing", "Route the follow-up? A confirm")


class RoundCap(unittest.TestCase):
    def test_the_eleventh_question_ends_the_trial(self):
        """@ac(WF-99:AC-08)"""
        repo = fresh_repo(self)
        scripted(repo)
        agent = FakeAgent(repo, then=scripted)
        result = drive(self, LocalEnv(repo), script(self, ROUTING), FakePersona(), agent)
        pauses = [r["id"] for r in store(repo) if r["type"] == "human_pause"]
        self.assertEqual(len(pauses), 11)
        self.assertEqual(resolutions(repo, pauses[-1]), [])
        self.assertEqual(len(agent.messages), 10)
        self.assertEqual((result["completed"], result["reason"], result["rounds"], len(result["answers"])),
                         (False, "round cap", 10, 10))

    def test_two_open_pauses_are_answered_oldest_first_with_one_resume(self):
        """@ac(WF-99:AC-08)"""
        repo = fresh_repo(self)
        p1 = pause(repo, "routing", "Route the follow-up FU-1?")
        p2 = pause(repo, "routing", "Route the follow-up FU-2?")
        agent = FakeAgent(repo, [lambda r: set_status(r, "in_review")])
        result = drive(self, LocalEnv(repo), script(self, ROUTING), FakePersona(), agent)
        self.assertEqual([r["detail"]["ref"] for r in resolutions(repo)], [p1, p2])
        self.assertEqual(len(agent.messages), 1)
        self.assertIn(p1, agent.messages[0])
        self.assertIn(p2, agent.messages[0])
        self.assertEqual((result["rounds"], result["completed"]), (1, True))

    def test_a_pause_older_than_twenty_records_is_found(self):
        """@ac(WF-99:AC-08)"""
        repo = fresh_repo(self)
        p1 = pause(repo, "routing", "Route the follow-up FU-1?")
        noise(repo, 21)
        agent = FakeAgent(repo, [lambda r: set_status(r, "in_review")])
        result = drive(self, LocalEnv(repo), script(self, ROUTING), FakePersona(), agent)
        self.assertEqual(len(resolutions(repo, p1)), 1)
        self.assertEqual(len(agent.messages), 1)
        self.assertTrue(result["completed"])

    def test_an_unreadable_store_line_is_skipped(self):
        """@ac(WF-99:AC-08) A half-written line never hides the open question."""
        repo = fresh_repo(self)
        p1 = pause(repo, "routing", "Route the follow-up FU-1?")
        with open(repo / STORE, "a") as fh:
            fh.write('{"type": "human_pa\nnull\n[1, 2]\n')
        agent = FakeAgent(repo, [lambda r: set_status(r, "in_review")])
        result = drive(self, LocalEnv(repo), script(self, ROUTING), FakePersona(), agent)
        self.assertEqual(len(resolutions(repo, p1)), 1)
        self.assertEqual((len(agent.messages), result["completed"]), (1, True))

    def test_a_blank_resolution_leaves_the_question_open(self):
        """@ac(WF-99:AC-08) As in the harness: a blank answer settles nothing."""
        repo = fresh_repo(self)
        p1 = pause(repo, "routing", "Route the follow-up FU-1?")
        blank = {"type": "resolution", "ticket": "-", "id": "blank0000001", "at": "2026-12-11T00:00:00+00:00",
                 "detail": {"ref": p1, "resolution": "  "}}
        with open(repo / STORE, "a") as fh:
            fh.write(json.dumps(blank) + "\n")
        agent = FakeAgent(repo, [lambda r: set_status(r, "in_review")])
        result = drive(self, LocalEnv(repo), script(self, ROUTING), FakePersona(), agent)
        self.assertEqual([r["detail"]["resolution"] for r in resolutions(repo, p1)], ["  ", "A: confirm as routed"])
        self.assertTrue(result["completed"])


if __name__ == "__main__":
    unittest.main()
