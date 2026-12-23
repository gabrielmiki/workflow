"""WF-170 AC-02: the identity stays private to meta.json (security invariant).

Seen from outside: every key and value of meta.json, every byte of run.md, and every file and folder name of the record.
"""

import json
import os
import unittest
from pathlib import Path

from run_capture_support import SKILL, Case, assistant, command, git, said

OWNERS = ("alice", "bob")
VERBATIM = ("repository_root", "skill_owner_root")


def names_in(folder: Path) -> list[str]:
    """The record folder's own name and every file and folder name under it."""
    found = [folder.name]
    for _root, dirs, files in os.walk(folder):
        found += dirs + files
    return found


class Private(Case):
    def setUp(self):
        super().setUp()
        self.root = self.repo_at(self.tmp / "Users" / "alice" / "pilot")
        self.owner = self.repo_at(self.tmp / "home" / "bob" / "skills")
        lines = [command(SKILL), said("see /Users/alice/notes"), said("ask /home/bob/inbox"),
                 assistant(writes=(f"{self.root}/VISION.md", "/Users/alice/notes/Y.md", "/home/bob/q/Z.md"))]
        self.t = self.transcript(lines)
        self.folder = self.capture_ok(self.t, "--skill-owner", str(self.owner), project=self.root)

    def test_the_two_roots_are_verbatim_in_meta_json(self):
        """@ac(WF-170:AC-02)"""
        meta = self.meta(self.folder)
        self.assertEqual(meta.get("repository_root"), str(self.root))
        self.assertIn("alice", meta.get("repository_root") or "")
        self.assertEqual(meta.get("skill_owner_root"), str(self.owner))
        self.assertIn("bob", meta.get("skill_owner_root") or "")

    def test_no_other_key_or_value_of_meta_json_holds_an_owner(self):
        """@ac(WF-170:AC-02)"""
        meta = self.meta(self.folder)
        for key in VERBATIM:
            self.assertIn(key, meta)
        rest = json.dumps({key: value for key, value in meta.items() if key not in VERBATIM})
        for owner in OWNERS:
            self.assertNotIn(owner, rest)

    def test_run_md_holds_no_owner_and_each_path_reads_private_or_relative(self):
        """@ac(WF-170:AC-02)"""
        raw = (self.folder / "run.md").read_bytes()
        for owner in OWNERS:
            self.assertNotIn(owner.encode(), raw)
        text = raw.decode()
        for expected in ("see [PRIVATE]/notes", "ask [PRIVATE]/inbox", "- VISION.md", "[PRIVATE]/notes/Y.md", "[PRIVATE]/q/Z.md"):
            self.assertIn(expected, text)

    def test_no_file_or_folder_name_of_the_record_holds_an_owner(self):
        """@ac(WF-170:AC-02)"""
        names = names_in(self.folder)
        self.assertIn("meta.json", names)
        for owner in OWNERS:
            self.assertEqual([name for name in names if owner in name], [])

    def test_a_variant_branch_naming_a_home_directory_is_redacted_in_meta_json(self):
        """@ac(WF-170:AC-02)"""
        git(self.owner, "switch", "-q", "-c", "x/home/bob/try", env=self.env)
        runs = self.tmp / "runs-variant"
        meta = self.meta(self.capture_ok(self.t, "--variant-from", str(self.owner), project=self.root, runs=runs))
        self.assertEqual(meta.get("variant_branch"), "x[PRIVATE]/try")
        rest = json.dumps({key: value for key, value in meta.items() if key not in VERBATIM})
        for owner in OWNERS:
            self.assertNotIn(owner, rest)

    def test_a_repository_whose_top_level_is_a_home_folder_names_no_owner_outside_the_roots(self):
        """@ac(WF-170:AC-02)"""
        home = self.repo_at(self.tmp / "Users" / "carol")
        folder = self.capture_ok(self.t, project=home, runs=self.tmp / "runs-home")
        meta = self.meta(folder)
        self.assertEqual(meta.get("repository_root"), str(home))
        rest = json.dumps({key: value for key, value in meta.items() if key not in VERBATIM})
        self.assertNotIn("carol", rest)
        self.assertEqual([name for name in names_in(folder) if "carol" in name], [])
        self.assertRegex(meta.get("repository_key") or "", r"^home-[0-9a-f]{16}$")

    def test_a_home_folder_named_with_a_space_names_no_owner_outside_the_roots(self):
        """@ac(WF-170:AC-02)"""
        home = self.repo_at(self.tmp / "Users" / "dan smith")
        folder = self.capture_ok(self.t, project=home, runs=self.tmp / "runs-space")
        meta = self.meta(folder)
        self.assertEqual(meta.get("repository_root"), str(home))
        self.assertEqual(meta.get("project"), "home")
        rest = json.dumps({key: value for key, value in meta.items() if key not in VERBATIM})
        for part in ("dan", "smith"):
            self.assertNotIn(part, rest)
            self.assertEqual([name for name in names_in(folder) if part in name], [])
        self.assertRegex(meta.get("repository_key") or "", r"^home-[0-9a-f]{16}$")


if __name__ == "__main__":
    unittest.main()
