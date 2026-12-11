"""WF-100 AC-05: every auth variable is scrubbed.  @ac(WF-100:AC-05)"""

import unittest

from bench_record_support import holding, task, tmpdir, trial, walk_bytes, write

ROWS = [
    ("all three", {"ANTHROPIC_API_KEY": "apikeyvalue0123456789abcdef",
                   "CLAUDE_CODE_OAUTH_TOKEN": "oauthvalue9876543210zyxwvu",
                   "ANTHROPIC_AUTH_TOKEN": "authtokenvalue1357924680qq"}),
    ("one a prefix of the other", {"ANTHROPIC_API_KEY": "abcd1234wxyz",
                                   "ANTHROPIC_AUTH_TOKEN": "abcd1234wxyzEFGH5678"}),
    ("trailing newline", {"ANTHROPIC_API_KEY": "newlinevalue24680abcdef\n"}),
]


class EveryVariable(unittest.TestCase):
    def _results(self, values):
        results = tmpdir(self, "wf100-results-")
        one = trial(results, name="t1")
        (one / "agent" / "claude.txt").write_text("".join(f"saw <{v}>\n" for v in values))
        return results, [(one, task(tmpdir(self)), 1)]

    def test_no_value_survives(self):
        for name, environ in ROWS:
            with self.subTest(name):
                values = [v.strip() for v in environ.values()]
                results, trials = self._results(values)
                write(self, results, trials, environ)
                for v in values:
                    self.assertEqual(holding(results, v), [], f"{v!r} survived")
                if name == "one a prefix of the other":
                    self.assertEqual(holding(results, "EFGH5678"), [], "the longer value's tail survived")

    def test_an_empty_value_changes_nothing(self):
        results, trials = self._results([])
        write(self, results, [], {})  # the records file, written with nothing to scrub
        before, _ = walk_bytes(results)
        write(self, results, [], {"ANTHROPIC_AUTH_TOKEN": ""})
        after, _ = walk_bytes(results)
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
