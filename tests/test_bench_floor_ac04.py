"""WF-103 AC-04: a cache file that cannot be read is ignored with a warning, and replaced."""

import json
import os
import unittest

from bench_floor_support import again, entry, first, floor_line, last_report, warnings

MARK = "content-of-the-file"


class Corrupted(unittest.TestCase):
    def setUp(self):
        self.w, code, _, err, _ = first(self, tasks=("t1",))
        self.assertEqual(code, 0, err)
        self.path, self.good = entry(self, self.w)

    def check(self, warned=1):
        """The next run warns, naming the file and not its content, and computes the floor."""
        code, _, err, jobs = again(self, self.w)
        self.assertEqual((code, len(jobs)), (0, 4), err)
        self.assertEqual(len(warnings(err)), warned, err)
        self.assertIn(str(self.path), warnings(err)[0])
        self.assertNotIn(MARK, err)
        self.assertNotIn("Traceback", err)
        return err

    def replaced(self):
        self.assertFalse(self.path.is_symlink())
        self.assertEqual(json.loads(self.path.read_text())["key"], self.good["key"])
        self.assertTrue(floor_line(last_report(self.w)).endswith("1 pair, computed in this run."))

    def bad(self, data):
        self.path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())
        self.check()
        self.replaced()

    def test_bytes_that_are_no_entry(self):
        """@ac(WF-103:AC-04)"""
        for name, data in {"truncated": json.dumps(self.good).encode()[:-20], "not UTF-8": b"\xff\xfe" + MARK.encode(),
                           "not an object": [MARK], "deep": b"[" * 100_000, "empty": b""}.items():
            with self.subTest(name):
                self.bad(data)

    def test_a_floor_that_is_not_a_number_of_at_least_zero(self):
        """@ac(WF-103:AC-04)"""
        for value in (-0.1, float("nan"), float("inf"), 10**400, True, MARK):
            with self.subTest(str(value)[:12]):
                self.bad({**self.good, "floor": {**self.good["floor"], "cost_usd": value}})

    def test_a_field_missing_or_of_another_kind(self):
        """@ac(WF-103:AC-04)"""
        floor = {k: v for k, v in self.good["floor"].items() if k != "cost_usd"}
        without = lambda name: {k: v for k, v in self.good.items() if k != name}  # noqa: E731
        for name, data in {
                "a measure": {**self.good, "floor": floor}, "floor": {**self.good, "floor": [MARK]},
                "no date": without("computed_at"), "date": {**self.good, "computed_at": MARK},
                "date without its zeros": {**self.good, "computed_at": "2026-1-2T3:4:5Z"},
                "one measure more": {**self.good, "floor": {**self.good["floor"], MARK: 1}},
                "date number": {**self.good, "computed_at": 5},
                "no pairs": without("pairs"), "pairs": {**self.good, "pairs": -1}, "pairs bool": {**self.good, "pairs": True},
                "another key": {**self.good, "key": {**self.good["key"], "machine": MARK}}}.items():
            with self.subTest(name):
                self.bad(data)

    def test_a_folder_in_its_place(self):
        """@ac(WF-103:AC-04)  It cannot be replaced either."""
        self.path.unlink()
        self.path.mkdir()
        self.check(warned=2)
        self.assertTrue(self.path.is_dir())
        self.assertTrue(floor_line(last_report(self.w)).endswith("not stored: it could not be written."))
        self.assertEqual([p.name for p in self.path.parent.iterdir()], [self.path.name])  # nothing half written

    def test_a_file_far_too_large(self):
        """@ac(WF-103:AC-04)  A valid entry, padded: it is not read whole."""
        self.bad(json.dumps(self.good).encode() + b" " * (2 * 1024 * 1024))

    def test_a_pipe_in_its_place(self):
        """@ac(WF-103:AC-04)  Opening it must not wait for a writer."""
        self.path.unlink()
        os.mkfifo(self.path)
        self.check()
        self.replaced()

    def test_a_planted_link_is_not_followed(self):
        """@ac(WF-103:AC-04)"""
        target = self.w.tmp / "outside.json"
        data = self.path.read_bytes()  # a valid entry: only the link is wrong
        target.write_bytes(data)
        self.path.unlink()
        self.path.symlink_to(target)
        self.check()
        self.replaced()
        self.assertEqual(target.read_bytes(), data)


if __name__ == "__main__":
    unittest.main()
