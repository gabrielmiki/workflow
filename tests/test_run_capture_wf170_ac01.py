"""WF-170 AC-01: the record names the execution repository and a key that tells clones apart."""

import hashlib
import re
import unittest
from pathlib import Path

from run_capture_support import SKILL, Case, assistant, command, git, said, set_back, skill_folder


def sha16(root: Path) -> str:
    return hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:16]


class Repository(Case):
    def lines(self, sid):
        return [command(SKILL, sid=sid), said("an answer", sid=sid), assistant({"input_tokens": 1, "output_tokens": 1}, sid=sid)]

    def pilot(self, path: Path) -> Path:
        """A repository at ``path`` with the skill at its top level and under ``sub/``, set back before T."""
        path.mkdir(parents=True)
        skill_folder(path)
        skill_folder(path / "sub")
        self.init_repo(path)
        set_back(path / ".claude")
        set_back(path / "sub" / ".claude")
        return path

    def outside(self):
        return sorted(item.name for item in self.tmp.iterdir())

    def test_clones_get_their_own_root_and_key_and_a_subfolder_the_same_ones(self):
        """@ac(WF-170:AC-01)"""
        first = self.pilot(self.tmp / "a" / "pilot")
        second = self.tmp / "b" / "pilot"
        second.parent.mkdir()
        git(self.tmp, "clone", "-q", str(first), str(second), env=self.env)
        set_back(second / ".claude")
        set_back(second / "sub" / ".claude")
        keys = {}
        for clone, sid in ((first, "s-a"), (second, "s-b")):
            t = self.transcript(self.lines(sid), f"{sid}.jsonl")
            top = self.meta(self.capture_ok(t, project=clone, runs=self.tmp / f"runs-{sid}-top"))
            sub = self.meta(self.capture_ok(t, project=clone / "sub", runs=self.tmp / f"runs-{sid}-sub"))
            with self.subTest(clone=str(clone)):
                self.assertEqual(top.get("repository_root"), str(clone))
                self.assertEqual(top.get("repository_key"), f"pilot-{sha16(clone)}")
                self.assertEqual((sub.get("repository_root"), sub.get("repository_key")),
                                 (top.get("repository_root"), top.get("repository_key")))
            keys[sid] = top.get("repository_key")
        self.assertNotEqual(keys["s-a"], keys["s-b"])

    def test_a_basename_with_other_characters_gives_dashes_in_the_key(self):
        """@ac(WF-170:AC-01)"""
        odd = self.pilot(self.tmp / "c" / "my pilot+x")
        meta = self.meta(self.capture_ok(self.transcript(self.lines("s-c")), project=odd))
        self.assertEqual(meta.get("repository_root"), str(odd))
        key = meta.get("repository_key") or ""
        self.assertRegex(key, r"^my-pilot-x-[0-9a-f]{16}$")
        self.assertEqual(key, f"my-pilot-x-{sha16(odd)}")

    def test_a_project_outside_any_repository_exits_2_and_writes_nothing(self):
        """@ac(WF-170:AC-01)"""
        loose = self.tmp / "loose" / "pdemo"
        set_back(skill_folder(loose))
        t = self.transcript(self.lines("s-1"))
        before = self.outside()
        done = self.capture(t, project=loose)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(str(t), done.stderr)
        self.assertIn("not in a Git repository", done.stderr)
        self.assertFalse(self.runs.exists())
        self.assertEqual(self.outside(), before)


if __name__ == "__main__":
    unittest.main()
