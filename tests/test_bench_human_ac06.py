"""WF-99 AC-06: a run in in_review is completed.  @ac(WF-99:AC-06)"""

import unittest

from bench_human_support import (FakeAgent, FakePersona, LocalEnv, drive, fresh_repo, pause,
                                 resolutions, script, set_status)


class InReview(unittest.TestCase):
    def test_a_run_in_review_is_completed_and_not_resumed(self):
        """@ac(WF-99:AC-06)"""
        for merge_pause in (False, True):
            with self.subTest(merge_pause=merge_pause):
                repo = fresh_repo(self)
                set_status(repo, "in_review")
                if merge_pause:
                    pause(repo, "merge", "PR is ready for your merge")
                agent, persona = FakeAgent(repo), FakePersona()
                result = drive(self, LocalEnv(repo), script(self), persona, agent)
                self.assertEqual((result["completed"], result["reason"], result["rounds"]), (True, None, 0))
                self.assertEqual(resolutions(repo), [])
                self.assertEqual(agent.messages, [])
                self.assertEqual(persona.calls, [])


if __name__ == "__main__":
    unittest.main()
