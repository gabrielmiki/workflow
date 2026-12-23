"""WF-167 AC-05: an input the import cannot place is refused and nothing is written."""

import importlib.util
import json
import unittest
from pathlib import Path

from run_backfill_support import DATE, NOTES, SESSION, Case, png
from run_feedback_support import png_bad_crc

from run_backfill_support import CAPTURE


def load_capture():
    spec = importlib.util.spec_from_file_location("run_capture", CAPTURE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

NO_SESSION = NOTES.replace(f"Session id of the original run: {SESSION}\n", "")
NO_DATE = NOTES.replace(f"Run on {DATE}, a made-up pilot.\n", "A made-up pilot.\n")
EMPTY_FEEDBACK = NOTES[:NOTES.index("## 0.")] + "## 0. My feedback on the run\n\n\n" + NOTES[NOTES.index("## 1."):]
NO_FEEDBACK = NOTES[:NOTES.index("## 0.")] + NOTES[NOTES.index("## 1."):]
GOOD_LOG = "## alpha, first (2026-03-01)\n\nLiked: it.\n\n## beta, second (2026-03-02)\n\nRough spots: it.\n"
MALFORMED = "## alpha first try 2026-03-01"
UNSAFE = "## ../x, y (2026-03-01)"


class Refusals(Case):
    def record(self, name: str, session):
        folder = self.runs / name
        folder.mkdir()
        (folder / "meta.json").write_text(json.dumps({"session_id": session, "skill": "made-up"}))

    def refused(self, done, source, reason: str):
        self.assertEqual(done.returncode, 2, done.stderr.decode(errors="replace"))
        self.assertEqual(done.stdout, b"")
        prefix = f"run_backfill: {source}: ".encode()
        self.assertTrue(done.stderr.startswith(prefix), done.stderr)
        self.assertEqual(done.stderr.count(b"\n"), 1, done.stderr)
        self.assertIn(reason.lower(), done.stderr[len(prefix):].decode().lower())

    def check(self, reason: str, *args, setup=None):
        if setup:
            setup()
        before = self.tree()
        done = self.backfill(*args)
        self.refused(done, args[1], reason)
        self.assertEqual(self.tree(), before, "the runs dir changed")

    def test_each_input_is_refused_with_its_reason_and_writes_nothing(self):
        """@ac(WF-167:AC-05)"""
        rows = (
            ("session id", lambda: ("notes", self.notes_file(NO_SESSION), "--project", "pilot"), None),
            ("date", lambda: ("notes", self.notes_file(NO_DATE), "--project", "pilot"), None),
            ("file name", lambda: ("notes", self.notes_file(name="demo-notes.md"), "--project", "pilot"), None),
            ("feedback section", lambda: ("notes", self.notes_file(EMPTY_FEEDBACK), "--project", "pilot",
                                          "--img", self.write("a.png", png())), None),
            ("feedback section", lambda: ("notes", self.notes_file(NO_FEEDBACK), "--project", "pilot",
                                          "--img", self.write("a.png", png())), None),
            ("already", lambda: ("notes", self.notes_file(), "--project", "pilot"),
             lambda: self.record("2026-01-01-other-elsewhere", SESSION)),
            ("already holds a record", lambda: ("notes", self.notes_file(), "--project", "pilot"),
             lambda: self.record(f"{DATE}-demo-pilot", "another-made-up-session")),
            # a missing image warns only once the checks pass: a refusal is the one stderr line
            ("already holds a record", lambda: ("notes", self.notes_file(), "--project", "pilot",
                                                "--img", "src/gone.png"),
             lambda: self.record(f"{DATE}-demo-pilot", "another-made-up-session")),
            ("file name", lambda: ("notes", self.notes_file(name="a b-run-notes.md"), "--project", "pilot"), None),
            (MALFORMED, lambda: ("log", self.log_file(GOOD_LOG + "\n" + MALFORMED + "\n\nNote.\n"), "--project",
                                 "pilot"), None),
            (UNSAFE, lambda: ("log", self.log_file(GOOD_LOG + "\n" + UNSAFE + "\n\nNote.\n"), "--project", "pilot"),
             None),
            ("already holds a record", lambda: ("log", self.log_file(GOOD_LOG), "--project", "pilot"),
             lambda: self.record("2026-03-02-beta-pilot", None)),
            ("project", lambda: ("notes", self.notes_file(), "--project", "a/b"), None),
            ("project", lambda: ("log", self.log_file(GOOD_LOG), "--project", "a/b"), None),
        )
        for n, (reason, argv, setup) in enumerate(rows):
            with self.subTest(row=n, reason=reason):
                self.tearDown_runs()
                self.check(reason, *argv(), setup=setup)

    def tearDown_runs(self):
        """A fresh, empty runs dir and input folder for the next row."""
        for folder in (self.runs, self.src):
            for path in sorted(folder.rglob("*"), reverse=True):
                path.rmdir() if path.is_dir() else path.unlink()

    def test_a_refusal_does_not_create_a_missing_runs_dir(self):
        """@ac(WF-167:AC-05)"""
        absent = self.tmp / "absent"
        source = self.notes_file(NO_SESSION)
        self.refused(self.backfill("notes", source, "--project", "pilot", runs_dir=absent), source, "session id")
        self.assertIsNone(self.tree(absent))

    def test_a_writer_refusal_does_not_create_a_missing_runs_dir_or_its_parents(self):
        """@ac(WF-167:AC-05)"""
        absent = self.tmp / "private" / "runs"
        source = self.notes_file()
        done = self.backfill("notes", source, "--project", "pilot", "--img", self.write("bad.png", png_bad_crc()),
                             runs_dir=absent)
        self.refused(done, source, "bad.png")
        self.assertFalse((self.tmp / "private").exists(), "a parent of the runs dir was left behind")

    def test_the_already_captured_rule_is_run_capture_s(self):
        """@ac(WF-167:AC-05)"""
        self.record("2026-01-01-a-x", SESSION)
        self.record("2026-01-02-b-x", None)
        (self.runs / "2026-01-03-c-x").mkdir()
        (self.runs / "2026-01-03-c-x" / "meta.json").write_text("not json")
        (self.runs / "2026-01-04-d-x").mkdir()
        (self.runs / "2026-01-04-d-x" / "meta.json").write_text("[]")
        capture = load_capture()
        captured = self.load().captured
        for session in (SESSION, "made-up-absent", None):
            with self.subTest(session=session):
                mine = captured(self.runs, session)
                self.assertEqual(mine and mine.name, capture.already_captured(self.runs, session))

    def test_an_empty_target_made_before_its_rename_is_refused_and_the_placed_records_taken_back(self):
        """@ac(WF-167:AC-05)"""
        module = self.load()
        real = module.write_item
        second = self.runs / "2026-03-02-beta-pilot"

        def write_item(stage, name, *rest):
            real(stage, name, *rest)
            if name == second.name:  # another writer makes the folder, empty, after the checks
                second.mkdir()

        module.write_item = write_item
        with self.assertRaises(module.Refused) as caught:
            module.import_log(self.log_file(GOOD_LOG), "pilot", self.runs)
        self.assertIn(f"{second.name} was taken during the import", str(caught.exception))
        self.assertEqual(self.records(), [second.name], "a placed record of the refused import stayed (review F-02)")
        self.assertEqual(list(second.iterdir()), [], "the other writer's folder was replaced")
        self.assertEqual([p.name for p in self.runs.iterdir()], [second.name], "the stage was left behind")

    def test_a_writer_refusal_removes_the_stage(self):
        """@ac(WF-167:AC-05)"""
        source = self.notes_file()
        before = self.tree()
        done = self.backfill("notes", source, "--project", "pilot", "--img", self.write("bad.png", png_bad_crc()))
        self.refused(done, source, "bad.png")
        self.assertEqual(self.tree(), before, "the runs dir changed")

    def test_a_target_taken_during_the_renames_is_refused_and_the_placed_records_taken_back(self):
        """@ac(WF-167:AC-05)"""
        module = self.load()
        real = module.os.rename
        calls = []

        def rename(src, dst):
            calls.append(dst)
            if len(calls) == 2:  # another writer fills the second target between the check and the rename
                self.record(Path(dst).name, "made-up-other")
            return real(src, dst)

        module.os.rename = rename
        try:
            with self.assertRaises(module.Refused) as caught:
                module.import_log(self.log_file(GOOD_LOG), "pilot", self.runs)
        finally:
            module.os.rename = real
        self.assertIn("could not place 2026-03-02-beta-pilot", str(caught.exception))
        self.assertEqual(self.records(), ["2026-03-02-beta-pilot"], "a placed record of the refused import stayed")
        self.assertEqual(self.meta(self.runs / "2026-03-02-beta-pilot")["session_id"], "made-up-other")


if __name__ == "__main__":
    unittest.main()
