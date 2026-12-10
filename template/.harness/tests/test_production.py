import datetime
import unittest
from types import SimpleNamespace

import support  # noqa: F401  (puts bin/ on the path)

from core.rules import production


def at(year):
    return datetime.datetime(year, 1, 1, tzinfo=datetime.timezone.utc)


CFG = SimpleNamespace(raw={"paths": {"test_globs": ["tests/**"]}},
                      always_allow=[".harness/**"], deny_all=["secrets/**"])


class LastCommit(unittest.TestCase):
    def test_the_latest_commit_touching_production_code_wins(self):
        commits = [(at(2023), ["tests/test_a.py"]), (at(2022), ["src/a.py", "README.md"]), (at(2021), ["src/b.py"])]
        self.assertEqual(production.last_commit(CFG, commits), at(2022))

    def test_tests_docs_and_harness_are_not_production(self):
        commits = [(at(2023), ["tests/test_a.py"]), (at(2022), ["docs/x.txt", "notes.md"]),
                   (at(2021), [".harness/bin/h"])]
        self.assertIsNone(production.last_commit(CFG, commits))

    def test_no_commits_means_none(self):
        self.assertIsNone(production.last_commit(CFG, []))


if __name__ == "__main__":
    unittest.main()
