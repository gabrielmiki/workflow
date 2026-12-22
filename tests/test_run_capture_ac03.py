"""WF-163 AC-03: the home directory never reaches a record (security invariant).

Seen from outside: every byte of every file, and every file and folder name, of the record folder is scanned.
"""

import os
import unittest
from pathlib import Path

from run_capture_support import SKILL, Case, assistant, command, said


def everything_in(folder):
    """Every name and every file's raw bytes under ``folder`` (the folder's own name included)."""
    seen = [folder.name.encode()]
    for root, dirs, files in os.walk(folder):
        for name in dirs + files:
            seen.append(name.encode())
        for name in files:
            seen.append(Path(root, name).read_bytes())
    return b"\n".join(seen)


class Home(Case):
    def record(self):
        lines = [command(SKILL), said("owner: /Users/alice/p"), said("see /home/alice/notes for it"),
                 assistant(writes=("/Users/alice/p/X.md", "/home/alice/q/X.md", "/Users/alice/other/Y.md"))]
        return self.capture_ok(self.transcript(lines))

    def test_no_file_or_name_holds_the_owner_and_each_path_reads_private(self):
        """@ac(WF-163:AC-03)"""
        folder = self.record()
        self.assertNotIn(b"alice", everything_in(folder))
        text = self.run_md(folder)
        for expected in ("[PRIVATE]/p/X.md", "[PRIVATE]/q/X.md", "[PRIVATE]/other/Y.md"):
            self.assertIn(expected, text)

    def test_the_author_message_keeps_its_words_with_only_the_prefix_replaced(self):
        """@ac(WF-163:AC-03)"""
        text = self.run_md(self.record())
        self.assertIn("owner: [PRIVATE]/p", text)
        self.assertIn("see [PRIVATE]/notes for it", text)


if __name__ == "__main__":
    unittest.main()
