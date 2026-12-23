"""WF-163 AC-01: meta.json holds the run's identity and token counts."""

import subprocess
import sys
import unittest

from run_capture_support import SKILL, Case, assistant, command, said


class Identity(Case):
    def test_identity_fields_with_a_builtin_command_first_under_a_far_east_zone(self):
        """@ac(WF-163:AC-01)"""
        lines = [command("model", ts="2026-03-04T23:30:00Z"), command(SKILL, ts="2026-03-04T23:30:30Z"),
                 said("first answer"), assistant({"input_tokens": 1, "output_tokens": 1})]
        # Kiritimati is UTC+14: the local date of 23:30Z is the 5th, so a local-date reading is caught on any host
        zone = {**self.env, "TZ": "Pacific/Kiritimati"}
        local = subprocess.run([sys.executable, "-c", "import datetime;print(datetime.datetime.fromtimestamp(1772667000).date())"],
                               env=zone, capture_output=True, text=True).stdout.strip()
        self.assertEqual(local, "2026-03-05", "this host has no zone data: the local-date mutant could not be told apart")
        meta = self.meta(self.capture_ok(self.transcript(lines), tz="Pacific/Kiritimati"))
        self.assertEqual(meta["session_id"], "s-1")
        self.assertEqual(meta["skill"], SKILL)
        self.assertEqual(meta["project"], "pdemo")
        self.assertEqual(meta["date"], "2026-03-04")

    def test_tokens_are_summed_and_a_line_without_usage_counts_zero(self):
        """@ac(WF-163:AC-01)"""
        lines = [command(SKILL), said("answer"),
                 assistant({"input_tokens": 100, "output_tokens": 20}),
                 assistant({"input_tokens": 50, "output_tokens": 5}),
                 assistant(None)]
        meta = self.meta(self.capture_ok(self.transcript(lines)))
        self.assertEqual(meta["input_tokens"], 150)
        self.assertEqual(meta["output_tokens"], 25)

    def test_a_timestamp_that_is_not_a_date_is_passed_over_for_the_next_one(self):
        """@ac(WF-163:AC-01)"""
        lines = [{**said("noise"), "timestamp": "../../docs"}, command(SKILL, ts="2026-03-04T23:30:00Z"), said("answer")]
        folder = self.capture_ok(self.transcript(lines))
        self.assertEqual(self.meta(folder)["date"], "2026-03-04")
        self.assertEqual(folder.name, "2026-03-04-project-vision-pdemo")


if __name__ == "__main__":
    unittest.main()
