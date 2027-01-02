"""WF-183 AC-01: the view's mermaid block holds the board's Mermaid source decoded, not HTML-escaped."""

import unittest

from write_view_support import Case


class Unescaped(Case):

    def test_escaped_edges_and_labels_are_decoded(self):
        """@ac(WF-183:AC-01)"""
        done, view = self.write_view('A --&gt; B\nC -- "x &amp; y" --&gt; D\nE &lt;--&gt; F')
        self.assertEqual(done.returncode, 0, done.stderr)
        block = self.mermaid_block(view)
        self.assertIsNotNone(block, view)
        lines = block.splitlines()
        self.assertIn("A --> B", lines)
        self.assertIn('C -- "x & y" --> D', lines)
        self.assertIn("E <--> F", lines)
        for entity in ("&gt;", "&lt;", "&amp;"):
            self.assertNotIn(entity, block)


if __name__ == "__main__":
    unittest.main()
