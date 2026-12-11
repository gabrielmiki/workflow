"""WF-99 AC-05: a run that stopped without a question is not resumed.  @ac(WF-99:AC-05)"""

import unittest

from bench_human_support import (FakeAgent, FakePersona, LocalEnv, drive, fresh_repo, pause,
                                 resolutions, script, set_status)


class NoQuestion(unittest.TestCase):
    def _check(self, repo):
        agent, persona = FakeAgent(repo), FakePersona()
        result = drive(self, LocalEnv(repo), script(self), persona, agent)
        self.assertEqual(agent.messages, [])
        self.assertEqual(persona.calls, [])
        self.assertEqual(resolutions(repo), [])
        self.assertEqual((result["completed"], result["reason"], result["rounds"]),
                         (False, "stopped without a question", 0))

    def test_a_run_with_no_open_question_is_not_resumed(self):
        """@ac(WF-99:AC-05)"""
        for status in (None, "in_progress", "aborted"):
            with self.subTest(status=status):
                repo = fresh_repo(self)
                if status is not None:
                    set_status(repo, status)
                self._check(repo)

    def test_a_pause_of_another_ticket_is_ignored(self):
        """@ac(WF-99:AC-05)"""
        repo = fresh_repo(self)
        set_status(repo, "in_progress")
        pause(repo, "technical", "a question of another ticket?", ticket="BENCH-2")
        self._check(repo)


if __name__ == "__main__":
    unittest.main()
