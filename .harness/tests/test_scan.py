import unittest

from support import CONFIG, RepoCase

from core.records import config
from core.tools import scan

NATIONAL_ID = "\n[review]\nscan_patterns = { national_id = '\\b\\d{3}\\.\\d{3}\\.\\d{3}-\\d{2}\\b' }\n"
TOKEN = "ghp_" + "a" * 36


class Scan(RepoCase):
    """One scanner for review and fleet: kinds and places, never the value."""

    config_text = CONFIG + NATIONAL_ID

    def setUp(self):
        super().setUp()
        self.cfg = config.load(self.root)

    def test_find_names_each_kind_in_pattern_order(self):
        self.assertEqual(scan.find(self.cfg, f"id 123.456.789-00 and {TOKEN}"),
                         ["GitHub token", "personal data (national_id)"])
        self.assertEqual(scan.find(self.cfg, "nothing here"), [])

    def test_find_in_file_gives_places_over_the_kept_lines(self):
        path = self.write("notes.md", f"clean\n{TOKEN}\nmine 123.456.789-00\nskip {TOKEN}\n")
        self.assertEqual(scan.find_in_file(self.cfg, path, keep=lambda line: not line.startswith("skip")),
                         ["notes.md:2: GitHub token", "notes.md:3: personal data (national_id)"])
        self.assertEqual(scan.find_in_file(self.cfg, self.root / "missing.md"), [])

    def test_no_value_is_echoed(self):
        path = self.write("notes.md", TOKEN + "\n")
        self.assertNotIn(TOKEN, "".join(scan.find_in_file(self.cfg, path)))


if __name__ == "__main__":
    unittest.main()
