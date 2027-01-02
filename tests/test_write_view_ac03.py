"""WF-183 AC-03: the block is decoded exactly once, after it is cut from the board."""

import unittest

from write_view_support import Case


class DecodedOnce(Case):

    def test_escaped_entity_and_pre_close_survive_one_decode(self):
        """@ac(WF-183:AC-03)"""
        done, view = self.write_view('A -- "a &amp;gt; b" --&gt; B\nC -- "x &lt;/pre&gt; y" --&gt; D')
        self.assertEqual(done.returncode, 0, done.stderr)
        block = self.mermaid_block(view)
        self.assertIsNotNone(block, view)
        self.assertEqual(block.splitlines(), ['A -- "a &gt; b" --> B', 'C -- "x </pre> y" --> D'])


if __name__ == "__main__":
    unittest.main()
