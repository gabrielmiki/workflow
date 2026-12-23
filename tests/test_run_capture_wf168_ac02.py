"""WF-168 AC-02: a record folder that is not a direct child of the runs dir is never written.

Seen from outside: the runs dir's tree with symlinks read as their link text (``tree``), the link's target, and the
top-level entries of the scratch folder. The project's ``.git/`` is not observed: ``git status`` refreshes its index.
"""

import importlib.util
import unittest

from run_capture_support import SCRIPT, SKILL, Case, assistant, command, said, tree

BASE = "2026-03-04-project-vision-pdemo"


class Contained(Case):
    def lines(self):
        return [command(SKILL), said("an answer"), assistant({"input_tokens": 1, "output_tokens": 1})]

    def refused(self, target):
        """Capture with ``<runs>/<BASE>`` a symlink to ``target``: exit 2 through the refusal path, nothing written."""
        t = self.transcript(self.lines())
        (self.runs / BASE).symlink_to(target)
        runs_before, outside_before = tree(self.runs), sorted(item.name for item in self.tmp.iterdir())
        done = self.capture(t)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(f"run_capture: {t} ", done.stderr)
        self.assertEqual(tree(self.runs), runs_before)
        self.assertEqual(sorted(item.name for item in self.tmp.iterdir()), outside_before)

    def test_row_1_a_symlink_to_a_folder_outside_is_refused(self):
        """@ac(WF-168:AC-02)"""
        outside = self.tmp / "outside"
        outside.mkdir()
        self.runs.mkdir()
        self.refused(outside)
        self.assertEqual(list(outside.iterdir()), [])

    def test_row_2_a_symlink_to_a_folder_nested_in_the_runs_dir_is_refused(self):
        """@ac(WF-168:AC-02)"""
        inner = self.runs / "sub" / "inner"
        inner.mkdir(parents=True)
        self.refused(inner)
        self.assertEqual(list(inner.iterdir()), [])

    def test_row_3_a_dangling_symlink_is_refused(self):
        """@ac(WF-168:AC-02)"""
        self.runs.mkdir()
        self.refused(self.tmp / "nowhere")
        self.assertFalse((self.tmp / "nowhere").exists())

    def test_a_symlink_to_a_sibling_folder_in_the_runs_dir_is_refused(self):
        """@ac(WF-168:AC-02)"""
        # directly under the runs dir, but another folder: the record would land under the wrong name
        sibling = self.runs / "other"
        sibling.mkdir(parents=True)
        self.refused(sibling)
        self.assertEqual(list(sibling.iterdir()), [])

    def refused_file(self, name, target):
        """A real record folder whose ``name`` is a symlink to ``target``: refused before anything is written."""
        (self.runs / BASE).mkdir(parents=True)
        (self.runs / BASE / name).symlink_to(target)
        t = self.transcript(self.lines())
        runs_before, outside_before = tree(self.runs), sorted(item.name for item in self.tmp.iterdir())
        done = self.capture(t)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(f"run_capture: {t} {BASE}/{name} in the runs dir is a symlink", done.stderr)
        self.assertEqual(tree(self.runs), runs_before)
        self.assertEqual(sorted(item.name for item in self.tmp.iterdir()), outside_before)

    def test_a_write_that_fails_exits_2_names_only_the_error_type_and_leaves_the_run_capturable(self):
        """@ac(WF-168:AC-02)"""
        # a folder where run.md goes is no symlink, so it passes the checks, and the write itself fails
        blocker = self.runs / BASE / "run.md"
        blocker.mkdir(parents=True)
        t = self.transcript(self.lines())
        before = tree(self.runs)
        done = self.capture(t)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertEqual(done.stderr, f"run_capture: {t} cannot write the record: IsADirectoryError\n")
        self.assertEqual(tree(self.runs), before)
        blocker.rmdir()
        self.assertEqual(self.capture(t).returncode, 0)
        self.assertTrue((self.runs / BASE / "meta.json").is_file())

    def test_a_run_md_symlinked_to_a_file_outside_is_refused_and_the_file_kept(self):
        """@ac(WF-168:AC-02)"""
        outside = self.tmp / "outside.md"
        outside.write_text("someone else's file\n")
        self.refused_file("run.md", outside)
        self.assertEqual(outside.read_text(), "someone else's file\n")

    def test_a_dangling_meta_json_symlink_is_refused_and_creates_nothing(self):
        """@ac(WF-168:AC-02)"""
        self.refused_file("meta.json", self.tmp / "nowhere.json")
        self.assertFalse((self.tmp / "nowhere.json").exists())

    def test_a_record_file_symlinked_after_the_check_is_not_followed(self):
        """@ac(WF-168:AC-02)"""
        # the check comes first and refuses every symlink it sees, so the write itself is pinned on its own
        spec = importlib.util.spec_from_file_location("run_capture_wf168_ac02", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        folder = self.tmp / "record"
        folder.mkdir()
        outside = self.tmp / "outside.md"
        outside.write_text("someone else's file\n")
        (folder / "run.md").symlink_to(outside)
        (folder / "meta.json").symlink_to(self.tmp / "nowhere.json")
        for name in ("run.md", "meta.json"):
            with self.subTest(name), self.assertRaises(OSError):
                module.write_file(folder / name, "the record\n")
        self.assertEqual(outside.read_text(), "someone else's file\n")
        self.assertFalse((self.tmp / "nowhere.json").exists())

    def test_a_record_folder_swapped_for_a_symlink_after_the_check_is_not_followed(self):
        """@ac(WF-168:AC-02)"""
        # review F-01: the folder is checked, then written; a symlink put in its place between the two is refused
        spec = importlib.util.spec_from_file_location("run_capture_wf168_ac02_folder", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        outside = self.tmp / "outside"
        outside.mkdir()
        self.runs.mkdir()
        (self.runs / BASE).symlink_to(outside)
        for name in ("run.md", "meta.json"):
            with self.subTest(name), self.assertRaises(OSError):
                module.write_file(self.runs / BASE / name, "the record\n")
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_runs_dir_that_is_a_symlink_is_captured_into_a_direct_child_of_its_target(self):
        """@ac(WF-168:AC-02)"""
        real = self.tmp / "real-runs"
        real.mkdir()
        link = self.tmp / "runs-link"
        link.symlink_to(real)
        folder = self.capture_ok(self.transcript(self.lines()), runs=link)
        self.assertEqual(folder.name, BASE)
        self.assertFalse((real / BASE).is_symlink())
        self.assertTrue((real / BASE / "meta.json").is_file())
        self.assertEqual(sorted(item.name for item in real.iterdir()), [BASE])


if __name__ == "__main__":
    unittest.main()
