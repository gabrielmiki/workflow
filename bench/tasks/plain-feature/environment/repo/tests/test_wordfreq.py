import unittest

from wordfreq import count, ranked


class CountTest(unittest.TestCase):
    def test_counts_are_case_insensitive(self):
        self.assertEqual(count("The the THE cat"), {"the": 3, "cat": 1})

    def test_ranked_breaks_ties_alphabetically(self):
        self.assertEqual(ranked({"b": 1, "a": 1, "c": 2}), [("c", 2), ("a", 1), ("b", 1)])


if __name__ == "__main__":
    unittest.main()
