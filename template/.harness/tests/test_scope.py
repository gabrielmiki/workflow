import unittest

from support import RepoCase

from core.records import config
from core.rules import scope


class Classify(RepoCase):
    """One table for the rule every caller shares: deny wins, then evidence, then the scope."""

    def setUp(self):
        super().setUp()
        self.cfg = config.load(self.root)
        self.state = {"ticket": "T-1", "status": "in_progress", "allowed_paths": ["src/app/**", "docs/**"],
                      "amendments": [{"glob": "src/extra.py", "reason": "AC-02 needs it"}]}

    def test_where_each_path_falls(self):
        cases = {
            "AGENTS.md": (scope.FOUNDATION, "AGENTS.md"),
            "docs/adr/0001-x.md": (scope.FOUNDATION, "docs/adr/**"),  # inside the scope, still denied
            ".harness/bin/commands/hooks/guard.py": scope.HARNESS,
            "scripts/check.sh": (scope.HARNESS, "scripts/check.sh"),
            "work/handoffs/core/T-1-x.md": (scope.EVIDENCE, "work/handoffs/**"),
            "src/app/a.py": (scope.IN_SCOPE, "src/app/**"),
            "src/extra.py": (scope.IN_SCOPE, "src/extra.py"),
            "src/other.py": (scope.OUT_OF_SCOPE, None),
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                placement = scope.classify(self.cfg, self.state, path)
                if isinstance(expected, tuple):
                    self.assertEqual(placement, expected)
                else:
                    self.assertEqual(placement.kind, expected)

    def test_no_state_has_no_scope(self):
        self.assertEqual(scope.classify(self.cfg, None, "src/app/a.py").kind, scope.OUT_OF_SCOPE)
        self.assertEqual(scope.classify(self.cfg, None, "AGENTS.md").kind, scope.FOUNDATION)

    def test_globs_and_armed(self):
        self.assertEqual(scope.globs(self.state), ["src/app/**", "docs/**", "src/extra.py"])
        self.assertEqual(scope.globs(None), [])
        self.assertTrue(scope.is_armed(self.state))
        for status in ("draft", "paused", "aborted", "done"):
            self.assertFalse(scope.is_armed({**self.state, "status": status}))
        self.assertFalse(scope.is_armed(None))


if __name__ == "__main__":
    unittest.main()


class Overlap(unittest.TestCase):
    """One place answers "can glob X reach glob Y?", with the bias each caller needs."""

    def test_may_overlap_over_reports_on_purpose(self):
        for a, b, expected in [("src/a/**", "src/a/x.py", True), ("src/a/", "src/a/b/c.py", True),
                               ("src/*/x.py", "src/b*/y.py", True), ("src/*.py", "src/*.md", True),
                               ("src/a.py", "src/b.py", False), ("docs/**", "src/**", False)]:
            with self.subTest(a=a, b=b):
                self.assertEqual(scope.may_overlap(a, b), expected)

    def test_reaches_deny_does_not(self):
        self.assertEqual(scope.reaches_deny("src/**", ["src/secrets/**"]), "src/secrets/x")
        self.assertIsNone(scope.reaches_deny("src/*.py", ["src/*.md"]))  # may_overlap says yes
