"""WF-99 AC-07: a failed answer or resume ends the trial.  @ac(WF-99:AC-07)"""

import unittest

from bench_human_support import (FakeAgent, FakePersona, LocalEnv, drive, entry, fresh_repo, pause,
                                 resolutions, script, set_status)


class Failures(unittest.TestCase):
    def _run(self, *, persona, fail=(), rc=0, cls="technical", question="design question?"):
        repo = fresh_repo(self)
        ref = pause(repo, cls, question)
        agent = FakeAgent(repo, [lambda r: set_status(r, "in_review")], rc=rc)
        s = script(self, entry("e1", "routing", ["follow-up"], "A: confirm as routed"))
        result = drive(self, LocalEnv(repo, fail=fail), s, persona, agent)
        self.assertFalse(result["completed"])
        return repo, ref, agent, result

    def test_a_blank_persona_answer_ends_the_trial(self):
        """@ac(WF-99:AC-07)"""
        repo, ref, agent, result = self._run(persona=FakePersona(["  \n"]))
        self.assertEqual(result["reason"], "persona empty")
        self.assertEqual(agent.messages, [])
        self.assertEqual(resolutions(repo, ref), [])
        self.assertEqual(result["persona"], 0)

    def test_a_persona_error_ends_the_trial(self):
        """@ac(WF-99:AC-07)"""
        repo, ref, agent, result = self._run(persona=FakePersona(error=RuntimeError("boom")))
        self.assertTrue(result["reason"].startswith("persona error: "), result["reason"])
        self.assertIn("boom", result["reason"])
        self.assertEqual(agent.messages, [])
        self.assertEqual(resolutions(repo, ref), [])
        self.assertEqual(result["persona"], 0)

    def test_a_failed_resolve_ends_the_trial(self):
        """@ac(WF-99:AC-07)"""
        _, _, agent, result = self._run(persona=FakePersona(), fail=["signal resolve"],
                                        cls="routing", question="Route the follow-up?")
        self.assertEqual(result["reason"], "resolve failed: exit 1")
        self.assertEqual(agent.messages, [])

    def test_a_failed_resume_ends_the_trial(self):
        """@ac(WF-99:AC-07)"""
        _, _, agent, result = self._run(persona=FakePersona(), rc=2, cls="routing",
                                        question="Route the follow-up?")
        self.assertEqual(result["reason"], "resume failed: exit 2")
        self.assertEqual(len(agent.messages), 1)


if __name__ == "__main__":
    unittest.main()
