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

    def test_a_resume_that_raises_ends_the_trial(self):
        """@ac(WF-99:AC-07) A resume that times out (Harbor raises) is a failed resume (review F-02)."""
        repo = fresh_repo(self)
        pause(repo, "routing", "Route the follow-up?")

        async def resume(message):
            raise RuntimeError("Command timed out after 5400 seconds")

        s = script(self, entry("e1", "routing", ["follow-up"], "A: confirm as routed"))
        result = drive(self, LocalEnv(repo), s, FakePersona(), resume)
        self.assertFalse(result["completed"])
        self.assertTrue(result["reason"].startswith("resume failed: "), result["reason"])
        self.assertIn("timed out", result["reason"])

    def test_a_failure_midway_through_a_round_keeps_the_earlier_answer(self):
        """@ac(WF-99:AC-07) Review F-03: the first answer of the round stays; nothing resumes."""
        for persona in (FakePersona(["  "]), FakePersona(error=RuntimeError("boom"))):
            with self.subTest(persona=persona.answers if persona.error is None else "error"):
                repo = fresh_repo(self)
                p1 = pause(repo, "routing", "Route the follow-up?")
                p2 = pause(repo, "technical", "design question?")
                agent = FakeAgent(repo)
                s = script(self, entry("e1", "routing", ["follow-up"], "A: confirm as routed"))
                result = drive(self, LocalEnv(repo), s, persona, agent)
                self.assertEqual([r["detail"]["resolution"] for r in resolutions(repo, p1)], ["A: confirm as routed"])
                self.assertEqual(resolutions(repo, p2), [])
                self.assertEqual([(a["pause"], a["by"]) for a in result["answers"]], [(p1, "script")])
                self.assertEqual((result["scripted"], result["persona"], result["rounds"]), (1, 0, 0))
                self.assertEqual(agent.messages, [])
                self.assertFalse(result["completed"])


if __name__ == "__main__":
    unittest.main()
