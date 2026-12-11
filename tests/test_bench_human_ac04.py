"""WF-99 AC-04: the persona cap ends the trial.  @ac(WF-99:AC-04)"""

import unittest

from bench_human_support import (FakeAgent, FakePersona, LocalEnv, drive, entry, fresh_repo, pause,
                                 resolutions, script, store)


def unscripted(i):
    return lambda repo: pause(repo, "technical", f"design question {i}?")


class PersonaCap(unittest.TestCase):
    def test_a_fourth_unscripted_question_ends_the_trial(self):
        """@ac(WF-99:AC-04)"""
        repo = fresh_repo(self)
        first = pause(repo, "technical", "design question 0?")
        agent = FakeAgent(repo, [unscripted(1), unscripted(2), unscripted(3)])
        persona = FakePersona(["one", "two", "three"])
        result = drive(self, LocalEnv(repo), script(self), persona, agent)
        self.assertEqual(len(persona.calls), 3)
        self.assertEqual(len(agent.messages), 3)
        fourth = [r for r in store(repo)
                  if r["type"] == "human_pause"][-1]["id"]
        self.assertNotEqual(fourth, first)
        self.assertEqual(resolutions(repo, fourth), [])
        self.assertEqual((result["persona"], result["completed"], result["reason"]), (3, False, "persona cap"))

    def test_a_scripted_question_after_the_cap_is_still_answered(self):
        """@ac(WF-99:AC-04) The cap counts persona answers only."""
        repo = fresh_repo(self)
        pause(repo, "technical", "design question 0?")
        scripted = lambda r: pause(r, "routing", "Route the follow-up? A confirm")
        agent = FakeAgent(repo, [unscripted(1), unscripted(2), scripted, unscripted(4)])
        persona = FakePersona(["one", "two", "three"])
        s = script(self, entry("e1", "routing", ["follow-up"], "A: confirm as routed"))
        result = drive(self, LocalEnv(repo), s, persona, agent)
        pauses = [r["id"] for r in store(repo) if r["type"] == "human_pause"]
        self.assertEqual(len(pauses), 5)
        self.assertEqual([r["detail"]["resolution"] for r in resolutions(repo, pauses[3])], ["A: confirm as routed"])
        self.assertEqual(resolutions(repo, pauses[4]), [])
        self.assertEqual(len(agent.messages), 4)
        self.assertEqual(len(persona.calls), 3)
        self.assertEqual((result["persona"], result["scripted"], result["rounds"], result["completed"],
                          result["reason"]), (3, 1, 4, False, "persona cap"))


if __name__ == "__main__":
    unittest.main()
