"""WF-170 AC-05: a skill that changed after the run is refused, not stamped.

T is the first timestamp of the transcript, 2026-03-04T23:30:00Z unless a row says otherwise; the fixture's files,
folders and commit are dated before it (run_capture_support.BEFORE).
"""

import os
import subprocess
import sys
import unittest

from run_capture_support import SKILL, T_EPOCH, Case, assistant, command, said, set_back

FILE = ".claude/skills/project-vision/SKILL.md"
FOLDER = ".claude/skills/project-vision"
LATER = T_EPOCH + 60


class ChangedAfter(Case):
    def lines(self, ts="2026-03-04T23:30:00Z"):
        return [command(SKILL, ts=ts), said("an answer"), assistant({"input_tokens": 1, "output_tokens": 1})]

    def outside(self):
        return sorted(item.name for item in self.tmp.iterdir())

    def refused(self, named: str, ts="2026-03-04T23:30:00Z", tz=None):
        t = self.transcript(self.lines(ts))
        before = self.outside()
        done = self.capture(t, tz=tz)
        self.assertEqual(done.returncode, 2, done.stderr)
        for expected in (str(t), named, "changed after the run"):
            self.assertIn(expected, done.stderr)
        self.assertNotIn(f"{self.project}/", done.stderr)
        self.assertFalse(self.runs.exists())
        self.assertEqual(self.outside(), before)
        return done.stderr

    def captured(self) -> dict:
        return self.meta(self.capture_ok(self.transcript(self.lines())))

    def test_row_1_nothing_changed_is_captured_and_clean(self):
        """@ac(WF-170:AC-05)"""
        self.assertIs(self.captured()["dirty"], False)

    def test_row_2_a_skill_file_modified_after_t_is_refused_by_name(self):
        """@ac(WF-170:AC-05)"""
        os.utime(self.skill_dir / "SKILL.md", (LATER, LATER))
        self.refused(FILE)

    def test_row_3_a_file_added_with_its_time_set_back_is_refused_by_the_folder(self):
        """@ac(WF-170:AC-05)"""
        added = self.skill_dir / "added.md"
        added.write_text("copied in\n")
        set_back(added)
        self.assertIn(f"{FOLDER} changed after the run", self.refused(FOLDER))

    def test_row_4_a_deleted_skill_file_is_refused_by_the_folder(self):
        """@ac(WF-170:AC-05)"""
        (self.skill_dir / "notes.md").unlink()
        self.assertIn(f"{FOLDER} changed after the run", self.refused(FOLDER))

    def test_row_5_a_commit_touching_the_skill_after_t_is_refused_by_the_commit(self):
        """@ac(WF-170:AC-05)"""
        (self.skill_dir / "SKILL.md").write_text("# changed and committed\n")
        commit = self.commit_all(self.project, "later", "2026-03-05T00:00:00Z")
        set_back(self.skill_dir)
        self.refused(commit)

    def test_row_6_an_uncommitted_edit_before_t_is_captured_and_dirty(self):
        """@ac(WF-170:AC-05)"""
        (self.skill_dir / "SKILL.md").write_text("# edited before the run\n")
        set_back(self.skill_dir)
        self.assertIs(self.captured()["dirty"], True)

    def test_row_7_a_commit_after_t_outside_the_skill_is_captured_and_clean(self):
        """@ac(WF-170:AC-05)"""
        (self.project / "README.md").write_text("later\n")
        self.commit_all(self.project, "readme", "2026-03-05T00:00:00Z")
        self.assertIs(self.captured()["dirty"], False)

    def test_row_8_a_file_outside_the_skill_modified_after_t_is_captured(self):
        """@ac(WF-170:AC-05)"""
        for path in (self.project / "VISION.md", self.project / ".claude" / "skills" / "other.md"):
            path.write_text("after the run\n")
            os.utime(path, (LATER, LATER))
        self.captured()

    def test_row_9_a_zoned_t_is_read_as_its_instant(self):
        """@ac(WF-170:AC-05)"""
        os.utime(self.skill_dir / "SKILL.md", (LATER, LATER))
        self.refused(FILE, ts="2026-03-05T13:30:00+14:00")

    def test_row_10_a_t_without_a_zone_is_read_as_utc(self):
        """@ac(WF-170:AC-05)"""
        os.utime(self.skill_dir / "SKILL.md", (LATER, LATER))
        # west of UTC, a local reading of 23:30 falls after the file's time and the row would be captured
        zone = {**self.env, "TZ": "America/Los_Angeles"}
        local = subprocess.run([sys.executable, "-c", f"import datetime;print(datetime.datetime.fromtimestamp({T_EPOCH}).hour)"],
                               env=zone, capture_output=True, text=True).stdout.strip()
        self.assertEqual(local, "15", "this host has no zone data: the local-time mutant could not be told apart")
        self.refused(FILE, ts="2026-03-04T23:30:00", tz="America/Los_Angeles")

    def test_a_dated_timestamp_that_is_not_iso_8601_is_passed_over_for_the_next_one(self):
        """@ac(WF-170:AC-05)"""
        lines = [{**said("noise"), "timestamp": "2026-03-09 not a time"}, *self.lines()]
        meta = self.meta(self.capture_ok(self.transcript(lines)))
        self.assertEqual(meta["date"], "2026-03-04")

    def test_a_date_without_a_time_is_passed_over_for_the_next_date_time(self):
        """@ac(WF-170:AC-05)"""
        # the skill's files were last changed on 2026-03-04 before 23:30; read as T, 2026-03-03 would refuse them
        os.utime(self.skill_dir / "SKILL.md", (T_EPOCH - 60, T_EPOCH - 60))
        lines = [{**said("noise"), "timestamp": "2026-03-03"}, *self.lines()]
        meta = self.meta(self.capture_ok(self.transcript(lines)))
        self.assertEqual(meta["date"], "2026-03-04")

    def test_a_symlinked_skill_file_whose_target_changed_after_t_is_refused_by_name(self):
        """@ac(WF-170:AC-05)"""
        target = self.tmp / "shared" / "SKILL.md"
        target.parent.mkdir()
        target.write_text("# shared skill\n")
        link = self.skill_dir / "SKILL.md"
        link.unlink()
        link.symlink_to(target)
        set_back(self.skill_dir)
        set_back(target.parent)
        target.write_text("# edited after the run\n")
        os.utime(target, (LATER, LATER))
        self.refused(FILE)


if __name__ == "__main__":
    unittest.main()
