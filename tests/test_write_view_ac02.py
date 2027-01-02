"""WF-183 AC-02: an image view (empty Mermaid block) links the image and writes no mermaid block."""

import unittest

from write_view_support import Case


class ImageView(Case):

    def test_image_replaces_the_mermaid_block(self):
        """@ac(WF-183:AC-02)"""
        done, view = self.write_view("", "context.svg")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("![Context](context.svg)", view.splitlines())
        self.assertNotIn("```mermaid", view)


if __name__ == "__main__":
    unittest.main()
