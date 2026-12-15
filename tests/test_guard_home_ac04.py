"""WF-124 AC-04: what the guard decides does not change."""

import unittest
from unittest import mock

from guard_home_support import HomeCase, guard


class SameDecision(HomeCase):
    repo_under_home = True

    def test_outside_and_inside_refusals_are_unchanged(self):
        """@ac(WF-124:AC-04)"""
        self.set_amendments(1)
        code, err, _, line = self.refuse(f"{self.h}/notes.md", tool="Edit")
        self.assertEqual(code, 2)
        self.assertIn(f"'{self.h}/notes.md' resolves outside the repository", err)
        d = line["detail"]
        self.assertEqual((d["reason"], d["tool"], d["amendments_used"]), ("outside_repo", "Edit", 1))

        code, err, _, line = self.refuse("/etc/hosts")
        self.assertEqual(code, 2)
        self.assertIn("'/etc/hosts' resolves outside", err)
        self.assertEqual((line["detail"]["path"], line["detail"]["reason"]), ("/etc/hosts", "outside_repo"))

        code, _, _, line = self.refuse("src/other/x.py")
        self.assertEqual(code, 2)
        self.assertEqual((line["detail"]["path"], line["detail"]["reason"]), ("src/other/x.py", "out_of_scope"))

    def test_a_failure_while_recording_still_refuses(self):
        """@ac(WF-124:AC-04): the record is telemetry; it never turns a refusal into exit 1 (fail open)."""
        payload = {"tool_name": "Write", "tool_input": {"file_path": f"{self.h}/notes.md"}, "session_id": "other",
                   "cwd": str(self.root)}
        import contextlib, io, json
        with mock.patch.object(guard, "block_detail", side_effect=RuntimeError("boom")), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(guard.main(io.StringIO(json.dumps(payload))), 2)


if __name__ == "__main__":
    unittest.main()
