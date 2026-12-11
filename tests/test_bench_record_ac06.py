"""WF-100 AC-06: a token in a known format is scrubbed even when it is not in the environment.
@ac(WF-100:AC-06)"""

import unittest

from bench_record_support import holding, task, tmpdir, trial, write

OAT = "sk-ant-oat01-" + "Ab3_dE6-gH9jK2mN5pQ8sT1vW4yZ7bC0eF3hJ6kL9"[:40]
API = "sk-ant-api03-" + "Zy9_xW8-vU7tS6rQ5pO4nM3lK2jI1hG0fE9dC8bA7"[:40]
SHORT = "sk-ant-" + "abcdefghijklmnopqrs"  # 19 characters after the prefix: below the format


class KnownFormats(unittest.TestCase):
    def test_formats_are_scrubbed_and_the_short_one_is_kept(self):
        self.assertEqual(len(OAT), 13 + 40)
        self.assertEqual(len(API), 13 + 40)
        results = tmpdir(self, "wf100-results-")
        one = trial(results, name="t1")
        log = one / "agent" / "setup" / "stdout.txt"
        log.parent.mkdir(parents=True)
        log.write_text(f"before {OAT} after\nbefore {API} after\nbefore {SHORT} after\n")
        write(self, results, [(one, task(tmpdir(self)), 1)], {})
        self.assertEqual(holding(results, OAT), [])
        self.assertEqual(holding(results, API), [])
        lines = log.read_text().splitlines()
        self.assertEqual(lines[2], f"before {SHORT} after")
        for line in lines[:2]:
            self.assertTrue(line.startswith("before ") and line.endswith(" after"), line)
            self.assertNotIn("sk-ant-", line)


if __name__ == "__main__":
    unittest.main()
