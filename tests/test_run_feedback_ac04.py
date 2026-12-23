"""WF-165 AC-04: anything that cannot be saved writes nothing and prints no success."""

import shutil
import struct
import tracemalloc
import unittest
import zlib

from run_feedback_support import (GIF, JPEG, PNG_SIGNATURE, WEBP, Case, chunk, item, jpeg_without_eoi, load_script, png,
                                  png_bad_crc, png_truncated, webp_wrong_size)

ONE_ITEM = item("FB-01", "liked", "2026-01-01", [], b"already here")


class Refusals(Case):
    def setUp(self):
        super().setUp()
        (self.record / "feedback.md").write_bytes(ONE_ITEM)
        self.bare = self.runs / "bare"
        self.bare.mkdir()

    def rows(self) -> list:
        runs = str(self.runs)
        base = ["--tag", "note", "--run", "r1", "--runs-dir", runs, "--json"]
        crc = self.source("crc.png", png_bad_crc())
        half = self.source("half.png", png_truncated())
        noeoi = self.source("noeoi.jpg", jpeg_without_eoi())
        size = self.source("size.webp", webp_wrong_size())
        gif = self.source("x.gif", GIF)
        text_png = self.source("x.png", b"not a picture, just words\n")
        bad = self.source("bad.png", png_bad_crc())
        good = self.source("good.png", png())
        as_path = f"../{self.runs.name}/r1"
        return [
            ("bad tag", self.argv("t", tag="great"), "great"),
            ("empty text", self.argv(""), "text"),
            ("blank text", self.argv(" \n\t "), "text"),
            ("missing image", self.argv("t", images=[self.src / "nope.png"]), "nope.png"),
            ("unsupported extension", self.argv("t", images=[gif]), "x.gif"),
            ("bad CRC", self.argv("t", images=[crc]), "crc.png"),
            ("truncated PNG", self.argv("t", images=[half]), "half.png"),
            ("JPEG without EOI", self.argv("t", images=[noeoi]), "noeoi.jpg"),
            ("WebP wrong size", self.argv("t", images=[size]), "size.webp"),
            ("text as PNG", self.argv("t", images=[text_png]), "x.png"),
            ("absent run", self.argv("t", run="nope"), "nope"),
            ("not a record", self.argv("t", run="bare"), "bare"),
            ("run is a path", self.argv("t", run=as_path), as_path),
            ("corrupt then valid", self.argv("t", images=[bad, good]), "bad.png"),
            ("no --", [*base, "t"], "--"),
            ("two texts", [*base, "--", "a", "b"], "--"),
            ("no --run", ["--tag", "note", "--runs-dir", runs, "--json", "--", "t"], "--run"),
        ]

    def test_each_row_exits_2_names_the_problem_and_writes_nothing(self):
        """@ac(WF-165:AC-04)"""
        # Control: the same files and command shape do save when nothing is wrong, so a refusal below is the
        # script's answer to the row, not a script that cannot run at all.
        control = self.make_record("control")
        ok = self.save("t", run=control.name, images=[self.source("ok.png", png()), self.source("ok.jpg", JPEG),
                                                      self.source("ok.webp", WEBP)])
        self.assertEqual(ok.returncode, 0, ok.stderr.decode(errors="replace"))
        rows = self.rows()
        self.assertEqual(len(rows), 17)
        for label, argv, named in rows:
            with self.subTest(label):
                done = self.run_argv(argv)
                self.assertEqual(done.returncode, 2, done.stderr.decode(errors="replace"))
                self.assertIn(named, done.stderr.decode(errors="replace"))
                self.assertEqual(done.stdout, b"")
                self.assertEqual(self.feedback(), ONE_ITEM)
                self.assertFalse((self.record / "images").exists(), "images/ was created")
                self.assertEqual(sorted(p.name for p in self.bare.iterdir()), [], "the folder with no meta.json changed")
            # Put the record back, so one row's fault shows as that row's failure only
            (self.record / "feedback.md").write_bytes(ONE_ITEM)
            shutil.rmtree(self.record / "images", ignore_errors=True)
            for leftover in self.bare.iterdir():
                leftover.unlink() if leftover.is_file() else shutil.rmtree(leftover)


class Bounded(unittest.TestCase):
    def test_checking_a_png_does_not_hold_its_decoded_pixels(self):
        """@ac(WF-165:AC-04)"""
        # 8192x8192 RGBA of zeros: about 255 KB on disk, 256 MiB decoded
        side = 8192
        row = b"\x00" * (1 + side * 4)
        z = zlib.compressobj(9)
        data = b"".join(z.compress(row) for _ in range(side)) + z.flush()
        big = (PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 6, 0, 0, 0))
               + chunk(b"IDAT", data) + chunk(b"IEND", b""))
        check_png = load_script().check_png
        tracemalloc.start()
        try:
            check_png(big)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 16 * 2**20, f"checking a {len(big)}-byte PNG peaked at {peak} bytes")


if __name__ == "__main__":
    unittest.main()
