"""WF-105 AC-02: only the answered reading of the ambiguous task passes, and nothing tells the agent which it is."""

import unittest

from bench_tasks_support import READINGS, altered, edit, failed, failed_in, hidden, named, real_trial, solved, task

ANSWER = 'if f"{p.delivered:%Y-%m}" == args.month'
OTHER = 'if f"{p.shipped:%Y-%m}" == args.month'


class Outcome(unittest.TestCase):
    def outcome(self, new):
        app = solved(self, READINGS)
        edit(self, app / "parcels.py", ANSWER, new)
        seen = hidden(self, READINGS, app)
        return failed(seen), named(seen, "test_answer_")


class WithoutDocker(Outcome):
    def test_the_month_of_shipping_fails_every_answer_test_and_only_those(self):
        """@ac(WF-105:AC-02)"""
        lost, answers = self.outcome(OTHER)
        self.assertTrue(answers)
        self.assertEqual(lost, answers)

    def test_both_dates_together_are_wrong_too(self):
        """@ac(WF-105:AC-02)"""
        for name, new in (("either", 'if args.month in (f"{p.shipped:%Y-%m}", f"{p.delivered:%Y-%m}")'),
                          ("both", 'if f"{p.shipped:%Y-%m}" == f"{p.delivered:%Y-%m}" == args.month')):
            with self.subTest(name):
                lost, answers = self.outcome(new)
                self.assertTrue(lost)
                self.assertLessEqual(set(lost), set(answers))

    def test_an_error_must_name_the_option(self):
        """@ac(WF-105:AC-02)  In any layout; argparse's usage line names it anyway and does not count."""
        for said, want in (('parser.error("bad value")', ["test_month_refuses_anything_else"]),
                           ('sys.exit(print("--month error: not YYYY-MM", file=sys.stderr) or 2)', [])):
            with self.subTest(said):
                app = solved(self, READINGS)
                edit(self, app / "parcels.py", 'raise argparse.ArgumentTypeError(f"not a month (YYYY-MM): {text!r}")',
                     'return "bad"')
                edit(self, app / "parcels.py", "    args = parser.parse_args(argv)\n",
                     f'    args = parser.parse_args(argv)\n    if args.month == "bad":\n        {said}\n')
                self.assertEqual(failed(hidden(self, READINGS, app)), want)

    def test_nothing_the_agent_reads_says_which_date_decides(self):
        """@ac(WF-105:AC-02)"""
        folder = task(self, READINGS)
        repo = folder / "environment" / "repo"
        files = [p for p in repo.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
        self.assertGreater(len(files), 2)
        for path, words in ((folder / "instruction.md", ("ship", "deliver")), *((p, ("month",)) for p in files),
                            (folder / "harness.toml", (READINGS, "ambig", "question", "ship", "deliver"))):
            for word in words:
                with self.subTest(path.name, word=word):
                    self.assertNotIn(word, path.read_text().casefold())


class RealTrial(Outcome):
    def test_the_other_reading_has_reward_0(self):
        """@ac(WF-105:AC-02)"""
        def other(text):
            self.assertEqual(text.count(ANSWER), 1)
            return text.replace(ANSWER, OTHER)

        t = real_trial(self, altered(self, READINGS, other), "oracle")
        self.assertEqual(t.reward, 0.0)
        lost, _ = self.outcome(OTHER)
        self.assertEqual(failed_in(t), lost)


if __name__ == "__main__":
    unittest.main()
