"""WF-100 AC-08: an expected question that was never asked is counted (WF-99 FU-5).
@ac(WF-100:AC-08)"""

import unittest

from bench_record_support import HUMAN_TOML, assert_missing, build, module, task, tmpdir, trial

THIRD = '''
[[questions]]
id = "q3"
class = "technical"
keywords = ["other"]
answer = "C"
'''
NOT_BOOL = HUMAN_TOML.replace('answer = "B"\nexpected = true', 'answer = "B"\nexpected = "yes"')


class ExpectedQuestions(unittest.TestCase):
    def test_an_expected_entry_nobody_asked_is_counted_and_a_plain_one_is_not(self):
        root = tmpdir(self)
        record = build(self, trial(root), task(root, HUMAN_TOML + THIRD))
        self.assertEqual(record["measures"]["expected_missed"], 1)

    def test_the_flag_defaults_to_false(self):
        root = tmpdir(self)
        script = module(self, "simulated_human").load_script(task(root, HUMAN_TOML + THIRD) / "human.toml")
        flags = {e.id: getattr(e, "expected", "no expected field") for e in script.entries}
        self.assertEqual(flags, {"q1": True, "q2": True, "q3": False})

    def test_a_flag_that_is_not_a_boolean_is_refused(self):
        root = tmpdir(self)
        t = task(root, NOT_BOOL)
        sh = module(self, "simulated_human")
        with self.assertRaises(sh.ScriptError) as caught:
            sh.load_script(t / "human.toml")
        self.assertIn("entry 2", str(caught.exception))
        self.assertIn("expected", str(caught.exception))
        record = build(self, trial(root), t)
        assert_missing(self, record, ["expected_missed"])



class OddAnswers(unittest.TestCase):
    def test_an_answer_row_with_a_non_string_entry_is_ignored(self):
        import copy
        from bench_record_support import HARNESS
        root = tmpdir(self)
        harness = copy.deepcopy(HARNESS)
        harness["human"]["answers"].append({"entry": ["q2"]})
        record = build(self, trial(root, harness=harness), task(root))
        self.assertEqual(record["measures"]["expected_missed"], 1)


if __name__ == "__main__":
    unittest.main()
