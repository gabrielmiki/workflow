"""WF-99 AC-01: the AC approval is approved and the run resumes.  @ac(WF-99:AC-01)"""

import unittest

from bench_human_support import (FakeAgent, FakePersona, LocalEnv, drive, entry, fresh_repo, pause,
                                 resolutions, script, set_status)


class ApprovalIsApproved(unittest.TestCase):
    def _run(self, question, entries=()):
        repo = fresh_repo(self)
        ref = pause(repo, "ac_approval", question)
        agent = FakeAgent(repo, [lambda r: set_status(r, "in_review")])
        persona = FakePersona()
        result = drive(self, LocalEnv(repo), script(self, *entries), persona, agent)
        return repo, ref, agent, persona, result

    def _check(self, repo, ref, agent, persona, result):
        res = resolutions(repo, ref)
        self.assertEqual([r["detail"]["resolution"] for r in res], ["approve"])
        self.assertEqual(len(agent.messages), 1)
        self.assertIn(ref, agent.messages[0])
        self.assertIn("approve", agent.messages[0])
        self.assertEqual(persona.calls, [])
        self.assertEqual([(a["pause"], a["class"], a["by"], a["entry"], a["answer"]) for a in result["answers"]],
                         [(ref, "ac_approval", "approve", None, "approve")])
        self.assertEqual((result["scripted"], result["persona"], result["rounds"]), (0, 0, 1))
        self.assertEqual((result["completed"], result["reason"]), (True, None))

    def test_an_ac_approval_is_answered_approve_and_the_run_resumes(self):
        """@ac(WF-99:AC-01)"""
        self._check(*self._run("Approve the ACs and scope? A approve, B change"))

    def test_an_approval_that_matches_an_entry_of_another_class_is_still_approve(self):
        """@ac(WF-99:AC-01)  Only an entry for approvals answers one (WF-105, AC-06)."""
        e = entry("e1", "technical", ["approve"], "B: change AC-02")
        self._check(*self._run("Approve the ACs and scope? A approve, B change", [e]))


if __name__ == "__main__":
    unittest.main()
