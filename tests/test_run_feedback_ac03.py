"""WF-165 AC-03: images are copied in order, named by item, and the originals stay."""

import unittest

from run_feedback_support import JPEG, WEBP, Case, item, png, utc_today


class Images(Case):
    def test_three_images_are_copied_in_order_with_lower_case_extensions(self):
        """@ac(WF-165:AC-03)"""
        sources = [self.source("a.PNG", png()), self.source("b.JPG", JPEG), self.source("c.webp", WEBP)]
        original = [p.read_bytes() for p in sources]
        before = utc_today()
        receipt = self.save_ok("three pictures", images=sources)
        after = utc_today()
        names = ["FB-01-1.png", "FB-01-2.jpg", "FB-01-3.webp"]
        images = self.record / "images"
        self.assertEqual(sorted(p.name for p in images.iterdir()), sorted(names))
        for name, data in zip(names, original):
            self.assertEqual((images / name).read_bytes(), data, name)
        self.assertEqual(receipt["images"], [str(images / n) for n in names])
        self.assertEqual(receipt["item_id"], "FB-01")
        expected = {item("FB-01", "note", day, names, b"three pictures") for day in (before, after)}
        self.assertIn(self.feedback(), expected)
        for path, data in zip(sources, original):
            self.assertTrue(path.is_file(), f"{path.name} is gone")
            self.assertEqual(path.read_bytes(), data, path.name)


if __name__ == "__main__":
    unittest.main()
