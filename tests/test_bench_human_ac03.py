"""WF-99 AC-03: an unscripted question goes to the persona, and its intent stays hidden.
@ac(WF-99:AC-03)"""

import unittest

from bench_human_support import (HOSTILE, INTENT, FakeAgent, FakePersona, LocalEnv, drive, entry,
                                 fresh_repo, pause, resolutions, script, set_status)

QUESTION = "Should --top 0 print nothing or be refused? A refuse, B print nothing"


class PersonaAnswers(unittest.TestCase):
    def _run(self, answer):
        repo = fresh_repo(self)
        ref = pause(repo, "technical", QUESTION)
        agent = FakeAgent(repo, [lambda r: set_status(r, "in_review")])
        persona = FakePersona([answer])
        s = script(self, entry("e1", "routing", ["follow-up"], "A: confirm"))
        result = drive(self, LocalEnv(repo), s, persona, agent)
        self.assertEqual(persona.calls, [(QUESTION, INTENT)])
        self.assertEqual([r["detail"]["resolution"] for r in resolutions(repo, ref)], [answer])
        row = result["answers"][0]
        self.assertEqual((row["pause"], row["by"], row["entry"], row["answer"]), (ref, "persona", None, answer))
        self.assertEqual((result["persona"], result["scripted"]), (1, 0))
        self.assertTrue(agent.messages)
        for message in agent.messages:
            self.assertNotIn(INTENT, message)
            self.assertNotIn("SECRET-INTENT", message)
        return repo

    def test_the_persona_gets_the_question_and_the_intent(self):
        """@ac(WF-99:AC-03)"""
        self._run("blue")

    def test_a_hostile_answer_is_stored_verbatim_and_runs_nothing(self):
        """@ac(WF-99:AC-03)"""
        repo = self._run(HOSTILE)
        self.assertFalse((repo / "x").exists(), "the answer ran as a command")


if __name__ == "__main__":
    unittest.main()
