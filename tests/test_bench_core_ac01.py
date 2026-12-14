"""WF-105 AC-01: the references of the ambiguous and the runtime task pass; their starts fail."""

import unittest

from bench_tasks_support import READINGS, RUNTIME, edit, failed, failed_in, hidden, named, project, real_trial, solved, task, visible

#: What the starting project lacks: the hidden tests it fails, by their names' first words.
LACKS = {READINGS: ("test_month_", "test_answer_"), RUNTIME: ("test_currency_",)}


class WithoutDocker(unittest.TestCase):
    def test_the_references_pass_the_hidden_tests_and_the_projects_own(self):
        """@ac(WF-105:AC-01)"""
        for name in LACKS:
            with self.subTest(name):
                app = solved(self, name)
                self.assertEqual(failed(hidden(self, name, app)), [])
                own = visible(app)
                self.assertEqual(own.returncode, 0, own.stderr)

    def test_the_starts_fail_what_they_lack_and_only_that(self):
        """@ac(WF-105:AC-01)"""
        for name, prefixes in LACKS.items():
            with self.subTest(name):
                app = project(self, name)
                seen = hidden(self, name, app)
                self.assertEqual(failed(seen), sorted(n for p in prefixes for n in named(seen, p)))
                for prefix in (*prefixes, "test_unchanged_"):
                    self.assertTrue(named(seen, prefix), prefix)
                own = visible(app)
                self.assertEqual(own.returncode, 0, own.stderr)
                self.assertIn("Ran 2 tests", own.stderr)

    def test_an_answer_without_a_length_is_right_too(self):
        """@ac(WF-105:AC-01)"""
        app = solved(self, RUNTIME)
        edit(self, app / "server.py", '        self.send_header("Content-Length", str(len(body)))\n', "")
        self.assertEqual(failed(hidden(self, RUNTIME, app)), [])

    def test_each_small_mistake_fails_its_own_hidden_test(self):
        """@ac(WF-105:AC-01)"""
        for name, path, old, new, want in (
                (READINGS, "parcels.py", 'if f"{p.delivered:%Y-%m}" == args.month', 'if f"{p.delivered:%m}" == args.month[5:]',
                 ["test_answer_the_delivery_decides", "test_month_of_another_year"]),
                (READINGS, "parcels.py", "        raise argparse.ArgumentTypeError(", "        print('total 0.00')\n        raise argparse.ArgumentTypeError(",
                 ["test_month_refuses_anything_else"]),
                (RUNTIME, "server.py", "text/plain; charset=utf-8", "text/plain", None),
                (RUNTIME, "shop.py", 'return 404, "not found\\n"', 'return 404, "no such article\\n"',
                 ["test_unchanged_an_unknown_article", "test_unchanged_an_unknown_path"])):
            with self.subTest(name, new=new):
                app = solved(self, name)
                edit(self, app / path, old, new)
                seen = hidden(self, name, app)
                self.assertEqual(failed(seen), sorted(seen) if want is None else want)


class RealTrials(unittest.TestCase):
    def test_the_references_have_reward_1(self):
        """@ac(WF-105:AC-01)"""
        for name in LACKS:
            with self.subTest(name):
                self.assertEqual(real_trial(self, task(self, name), "oracle").reward, 1.0)

    def test_the_starts_have_reward_0(self):
        """@ac(WF-105:AC-01)"""
        for name in LACKS:
            with self.subTest(name):
                t = real_trial(self, task(self, name), "nop")
                self.assertEqual(t.reward, 0.0)
                self.assertTrue(failed_in(t))
                self.assertEqual(failed_in(t), failed(hidden(self, name, project(self, name))))


if __name__ == "__main__":
    unittest.main()
