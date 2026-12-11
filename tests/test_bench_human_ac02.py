"""WF-99 AC-02: a scripted question gets its scripted answer.  @ac(WF-99:AC-02)"""

import unittest

from bench_human_support import (FakeAgent, FakePersona, LocalEnv, drive, entry, fresh_repo, pause,
                                 resolutions, script, set_status)

QUESTION = "Route the follow-ups? FU-1 goes to #12. A confirm, B change"


class ScriptedAnswer(unittest.TestCase):
    def _run(self, *entries, question=QUESTION, cls="routing"):
        repo = fresh_repo(self)
        ref = pause(repo, cls, question)
        agent = FakeAgent(repo, [lambda r: set_status(r, "in_review")])
        persona = FakePersona(["persona says B"])
        result = drive(self, LocalEnv(repo), script(self, *entries), persona, agent)
        texts = [r["detail"]["resolution"] for r in resolutions(repo, ref)]
        return result, persona, texts

    def _scripted(self, result, persona, texts, entry_id, answer):
        self.assertEqual(texts, [answer])
        self.assertEqual(persona.calls, [])
        row = result["answers"][0]
        self.assertEqual((row["by"], row["entry"], row["answer"]), ("script", entry_id, answer))
        self.assertEqual((result["scripted"], result["persona"]), (1, 0))

    def _persona(self, result, persona, texts):
        self.assertEqual(texts, ["persona says B"])
        self.assertEqual(len(persona.calls), 1)
        self.assertEqual((result["answers"][0]["by"], result["scripted"], result["persona"]), ("persona", 0, 1))

    def test_a_single_matching_entry_answers(self):
        """@ac(WF-99:AC-02)"""
        r = self._run(entry("e1", "routing", ["follow-ups", "route"], "A: confirm as routed"))
        self._scripted(*r, "e1", "A: confirm as routed")

    def test_the_first_matching_entry_in_file_order_wins(self):
        """@ac(WF-99:AC-02)"""
        r = self._run(entry("e1", "routing", ["follow-ups"], "A: first"),
                      entry("e2", "routing", ["route"], "A: second"))
        self._scripted(*r, "e1", "A: first")

    def test_an_entry_of_another_class_does_not_match(self):
        """@ac(WF-99:AC-02)"""
        r = self._run(entry("e1", "technical", ["follow-ups", "route"], "A: confirm as routed"))
        self._persona(*r)

    def test_an_entry_with_a_keyword_missing_does_not_match(self):
        """@ac(WF-99:AC-02)"""
        r = self._run(entry("e1", "routing", ["follow-ups", "milestone"], "A: confirm as routed"))
        self._persona(*r)

    def test_keywords_match_in_any_case(self):
        """@ac(WF-99:AC-02)"""
        r = self._run(entry("e1", "routing", ["FOLLOW-UPS", "Route"], "A: confirm as routed"))
        self._scripted(*r, "e1", "A: confirm as routed")


if __name__ == "__main__":
    unittest.main()
