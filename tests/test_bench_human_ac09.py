"""WF-99 AC-09: a task's question script is checked before a model trial starts.  @ac(WF-99:AC-09)"""

import shutil
import tempfile
import unittest
from pathlib import Path

from bench_harness_support import TASK, RecordingEnv, run_steps, trial_mod
from bench_human_support import entry

MODEL = "claude-sonnet-5-5"
GOOD_ENTRY = entry("e1", "routing", ["follow-up"], "A: confirm")


def without(field):
    lines = [l for l in GOOD_ENTRY.splitlines() if not l.startswith(f"{field} =")]
    return "\n".join(lines) + "\n"


CASES = [
    # (name, human.toml text or None for missing, substrings the error holds)
    ("missing", None, ["human.toml", "missing"]),
    ("not toml", "intent = \n[[", ["human.toml", "TOML"]),
    ("no intent", GOOD_ENTRY, ["human.toml", "intent"]),
    ("blank intent", 'intent = "  "\n' + GOOD_ENTRY, ["human.toml", "intent"]),
    ("no id", 'intent = "i"\n' + without("id"), ["human.toml", "entry 1", "no id"]),
    ("no class", 'intent = "i"\n' + without("class"), ["human.toml", "entry 1", "class"]),
    ("no answer", 'intent = "i"\n' + without("answer"), ["human.toml", "entry 1", "answer"]),
    ("no keywords", 'intent = "i"\n' + without("keywords"), ["human.toml", "entry 1", "keywords"]),
    ("empty keywords", 'intent = "i"\n' + GOOD_ENTRY.replace('["follow-up"]', "[]"),
     ["human.toml", "entry 1", "keywords"]),
    ("questions not an array", 'intent = "i"\nquestions = "e1"\n', ["human.toml", "questions"]),
    ("entry not a table", 'intent = "i"\nquestions = ["e1"]\n', ["human.toml", "entry 1", "table"]),
    ("duplicate id", 'intent = "i"\n' + GOOD_ENTRY + "\n" + GOOD_ENTRY, ["human.toml", "duplicate id"]),
]


class ScriptChecked(unittest.TestCase):
    def _task(self, text):
        tmp = Path(tempfile.mkdtemp(prefix="wf99-task-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        task = tmp / "plain-feature"
        shutil.copytree(TASK, task, ignore=shutil.ignore_patterns("human.toml"))
        if text is not None:
            (task / "human.toml").write_text(text)
        return task

    def test_a_bad_script_fails_before_anything_runs(self):
        """@ac(WF-99:AC-09)"""
        for name, text, needles in CASES:
            with self.subTest(name):
                env = RecordingEnv()
                _, err = run_steps(self, env, mode="model", model=MODEL, task_dir=self._task(text))
                self.assertIsNotNone(err, "the trial ran")
                self.assertIsInstance(err, trial_mod(self).StepError)
                for needle in needles:
                    self.assertIn(needle, str(err))
                self.assertEqual(env.calls, [])

    def test_a_good_script_lets_the_trial_run(self):
        """@ac(WF-99:AC-09) The control row: the same task with a valid script reaches the cycle."""
        env = RecordingEnv()
        _, err = run_steps(self, env, mode="model", model=MODEL,
                           task_dir=self._task('intent = "i"\n' + GOOD_ENTRY))
        self.assertIsNone(err)
        self.assertTrue(any("h cycle BENCH-1" in c[1] for c in env.execs()))

    def test_a_no_model_trial_does_not_read_the_script(self):
        """@ac(WF-99:AC-09)"""
        env = RecordingEnv()
        _, err = run_steps(self, env, mode="no-model", task_dir=self._task(None))
        self.assertIsNone(err)
        self.assertTrue(any("solve.sh" in c[1] for c in env.execs()))


if __name__ == "__main__":
    unittest.main()
