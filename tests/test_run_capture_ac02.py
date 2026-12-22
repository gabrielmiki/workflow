"""WF-163 AC-02: run.md keeps the author's words and the files written."""

import unittest

from run_capture_support import SKILL, Case, assistant, command, said, tool_result

M1 = "first answer"
M2 = "  indented start\nsecond line\n    tail"
M3 = "third answer"


class RunMd(Case):
    def test_messages_verbatim_in_order_then_the_paths_once_each_and_nothing_else(self):
        """@ac(WF-163:AC-02)"""
        p = str(self.project)
        lines = [command(SKILL), said(M1), tool_result("TOOLOUT-1"),
                 assistant(writes=(f"{p}/VISION.md",)), said(M2),
                 said("<local-command-stdout>LOCALOUT-1</local-command-stdout>"),
                 assistant(writes=(f"{p}/GLOSSARY.md", f"{p}/VISION.md")), said(M3)]
        text = self.run_md(self.capture_ok(self.transcript(lines)))
        self.assertIn("/project-vision", text.splitlines()[0])
        self.assertNotIn("<command-name>", text)
        self.assertEqual(text.count("/project-vision"), 1)
        for excluded in ("TOOLOUT-1", "LOCALOUT-1"):
            self.assertNotIn(excluded, text)
        at = [text.find(m) for m in (M1, M2, M3)]
        self.assertTrue(all(i >= 0 for i in at), f"a message is missing or changed: {at}")
        self.assertEqual(at, sorted(at))
        tail = text[at[2] + len(M3):]
        self.assertEqual(tail.count("VISION.md"), 1)
        self.assertEqual(tail.count("GLOSSARY.md"), 1)
        self.assertLess(tail.index("VISION.md"), tail.index("GLOSSARY.md"))
        self.assertNotIn(p, text)


if __name__ == "__main__":
    unittest.main()
