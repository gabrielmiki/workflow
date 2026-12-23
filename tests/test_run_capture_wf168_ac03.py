"""WF-168 AC-03: further home-directory forms are redacted (security invariant).

Seen from outside: every file and folder name and every byte of the record, stdout and stderr. ``meta.json`` keeps
``repository_root`` and ``skill_owner_root`` verbatim (WF-170 AC-02); every other field is scanned.
"""

import importlib.util
import json
import os
import unittest
from pathlib import Path

from run_capture_support import SCRIPT, SKILL, Case, assistant, command, said

VERBATIM = ("repository_root", "skill_owner_root")
OWNERS = ("bob", "smith")
# each form as written, and as it reads in the record; each row has its own tail, so a row left unredacted shows alone
FORMS = {"/root/x1": "[PRIVATE]/x1", "/users/bob/x2": "[PRIVATE]/x2", "/HOME/bob/x3": "[PRIVATE]/x3",
         "C:\\Users\\bob\\x4": "[PRIVATE]\\x4", "/Users/bob smith/x5": "[PRIVATE]/x5",
         "C:\\Users\\bob smith\\x6": "[PRIVATE]\\x6"}
KEPT = ("/rootfs/x", "/homework/x", "/users2/x")
EDGES = {"see /Users/bob and /home/bob/notes": "see [PRIVATE] and [PRIVATE]/notes",
         "see /Users/bob and src/x": "see [PRIVATE]/x"}


def names_in(folder: Path) -> list[str]:
    found = [folder.name]
    for _root, dirs, files in os.walk(folder):
        found += dirs + files
    return found


def loaded():
    spec = importlib.util.spec_from_file_location("run_capture_wf168_ac03", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WindowsHomeFolder(unittest.TestCase):
    def test_a_windows_home_folder_is_named_home(self):
        """@ac(WF-168:AC-03)"""
        # a Windows path cannot be a --project on this host: the pin reads the folder-name rule itself
        public_name = loaded().public_name
        for folder in ("C:\\Users\\bob", "c:\\users\\bob smith"):
            with self.subTest(folder):
                self.assertEqual(public_name(Path(folder)), "home")


class MoreHomes(Case):
    def setUp(self):
        super().setUp()
        self.home = self.repo_at(self.tmp / "users" / "bob")
        messages = [*FORMS, *KEPT, *EDGES]
        lines = [command(SKILL), *(said(text) for text in messages), assistant(writes=tuple(FORMS))]
        self.done = self.capture(self.transcript(lines), project=self.home)
        self.assertEqual(self.done.returncode, 0, self.done.stderr)
        self.folder = self.only_record()

    def test_no_name_byte_or_output_holds_the_owner(self):
        """@ac(WF-168:AC-03)"""
        raw = (self.folder / "run.md").read_bytes()
        meta = self.meta(self.folder)
        rest = json.dumps({key: value for key, value in meta.items() if key not in VERBATIM})
        for owner in OWNERS:
            with self.subTest(owner):
                self.assertNotIn(owner.encode(), raw)
                self.assertNotIn(owner, rest)
                self.assertEqual([name for name in names_in(self.folder) if owner in name], [])
                # stdout is the record folder: scanned past the scratch prefix, whose random part is not the record's
                self.assertEqual(self.done.stdout.strip(), str(self.folder))
                self.assertNotIn(owner, self.done.stdout.strip().removeprefix(str(self.runs)))
                self.assertNotIn(owner, self.done.stderr)

    def test_each_form_reads_as_its_row_in_messages_and_in_written_paths(self):
        """@ac(WF-168:AC-03)"""
        text = self.run_md(self.folder)
        for written, reads in FORMS.items():
            with self.subTest(written):
                self.assertIn(f"\n{reads}\n", text)
                self.assertIn(f"\n- {reads}", text)

    def test_words_around_a_home_are_kept_and_lookalikes_are_left_as_written(self):
        """@ac(WF-168:AC-03)"""
        text = self.run_md(self.folder)
        for written in KEPT:
            with self.subTest(written):
                self.assertIn(f"\n{written}\n", text)
        for written, reads in EDGES.items():
            with self.subTest(written):
                self.assertIn(f"\n{reads}\n", text)


if __name__ == "__main__":
    unittest.main()
