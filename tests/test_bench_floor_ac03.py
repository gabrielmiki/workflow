"""WF-103 AC-03: a floor is computed again when anything that shapes a trial has changed."""

import itertools
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bench_ab_support import ROOT, world
from bench_floor_support import FLOOR, again, costs, entry, commit, entries, first, floor_line, floor_mod, last_report


class Recomputed(unittest.TestCase):
    def check(self, w, *extra, floor_calls=4, **kw):
        """The run in ``w`` computes a floor, beside the ones already there."""
        before = {p: p.read_bytes() for p in entries(w)}
        code, _, err, jobs = again(self, w, [], *extra, **kw)
        self.assertEqual(code, 0, err)
        self.assertEqual(sum(j.startswith("floor-") for j in jobs), floor_calls, jobs)
        self.assertEqual(len(entries(w)), len(before) + 1)
        for path, data in before.items():
            self.assertEqual(path.read_bytes(), data)
        self.assertIn("computed in this run.", floor_line(last_report(w)))

    def test_each_field_of_the_key(self):
        """@ac(WF-103:AC-03)"""
        floor_mod(self)
        w = world(self, tasks=("t1", "t2"))
        self.check(w)
        self.check(w, "--model", "claude-opus-5-5")
        self.check(w, "--machine", "lab-2")
        self.check(w, "--trial-cap", "5")
        self.check(w, checks={"t2:checksum": "another"})
        w.environ["FAKE_HARBOR_VERSION"] = "0.29.0"
        self.check(w)
        commit(w, "base")
        self.check(w)
        self.check(w, level="full", floor_calls=12)  # the same tasks, more repeats
        shutil.copytree(w.suite / "t1", w.suite / "t3")
        self.check(w, level="full", floor_calls=18)

    def test_the_benchmarks_own_code(self):
        """@ac(WF-103:AC-03)"""
        mod = floor_mod(self)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "bench"
            names = [p.relative_to(ROOT / "bench") for d in ("", "harbor_agents")
                     for p in (ROOT / "bench" / d).glob("*.py")]
            for name in names:
                (copy / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / "bench" / name, copy / name)
            same = mod.setup(copy)
            self.assertEqual(same, mod.setup())
            self.assertGreater(len(names), 10)
            for name in names:
                data = (copy / name).read_bytes()
                (copy / name).write_bytes(data + b"#")
                left_out = str(name) in ("ab.py", "budget.py", "publish.py", "scan.py")  # the last two: WF-110
                self.assertEqual(mod.setup(copy) == same, left_out, name)
                (copy / name).write_bytes(data)
            (copy / "new.py").write_text("")
            self.assertNotEqual(mod.setup(copy), same)
            (copy / "new.py").unlink()
            (copy / "usage.py").rename(copy / "usage2.py")
            self.assertNotEqual(mod.setup(copy), same)


class NotStored(unittest.TestCase):
    def check(self, why, outcomes=(), **kw):
        w, code, _, err, jobs = first(self, outcomes, **kw)
        self.assertEqual((code, jobs[:4], len(jobs)), (0, FLOOR, 8), err)
        self.assertEqual(entries(w), [])
        self.assertTrue(floor_line(last_report(w)).endswith(f"computed in this run, not stored: {why}."), last_report(w))

    def test_a_hash_smoke_does_not_report(self):
        """@ac(WF-103:AC-03)"""
        self.check("a task's hash is not known", checks={"t1:checksum": None})
        for value in (5, ""):  # not text
            self.check("a task's hash is not known", checks={"t1:checksum": value})
        self.check("a task's hash is not known", checks={"t2:nop": {"reward": 0.0, "checksum": "another"}})

    def test_an_entry_with_an_unknown_hash_is_never_read(self):
        """@ac(WF-103:AC-03)"""
        mod = floor_mod(self)
        w, code, _, err, _ = first(self)
        self.assertEqual(code, 0, err)
        path, good = entry(self, w)
        key = {**good["key"], "tasks": {"t1": None, "t2": "sum-t2"}}
        mod.path(w.floors, key).write_text(json.dumps({**good, "key": key}))
        code, _, err, jobs = again(self, w, checks={"t1:checksum": None})
        self.assertEqual((code, jobs[:4]), (0, FLOOR), err)

    def test_trials_that_do_not_match_the_key(self):
        """@ac(WF-103:AC-03)"""
        why = "its trials do not match the key"
        self.check(why, [{"model": "another-model"}] * 4)
        self.check(why, [{"checksum": "another"}] * 2)

    def test_the_benchmarks_code_unreadable_after_the_floor_run(self):
        """@ac(WF-103:AC-03)  The floor was paid for: the run goes on."""
        mod = floor_mod(self)
        with mock.patch.object(mod, "setup", side_effect=itertools.chain(["before"], itertools.repeat(OSError("gone")))):
            self.check("its trials do not match the key")

    def test_a_smoke_result_missing_or_not_to_be_trusted(self):
        """@ac(WF-103:AC-03)  All four smoke trials must report the hash."""
        mod = floor_mod(self)
        with tempfile.TemporaryDirectory() as tmp:
            smoke, good = Path(tmp) / "smoke", '{"task_checksum": "x"}'
            (Path(tmp) / "r.json").write_text(good)
            files = [smoke / check / "job" / "trial" / "result.json" for check in ("oracle", "nop", "hidden", "harness")]
            for file in files:
                file.parent.mkdir(parents=True)
                file.write_text(good)
            self.assertEqual(mod.task_hash(smoke), "x")
            for file in files:
                file.unlink()
                self.assertIsNone(mod.task_hash(smoke), f"without {file.parts[-4]}")
                file.symlink_to(Path(tmp) / "r.json")
                self.assertIsNone(mod.task_hash(smoke), "a link")
                file.unlink()
                for other in ('{"task_checksum": ["x"]}', '["x"]', "not JSON", "[" * 100_000):
                    file.write_text(other)
                    self.assertIsNone(mod.task_hash(smoke), other[:20])
                file.write_text(good)
            self.assertEqual(mod.task_hash(smoke), "x")

    def test_a_smoke_trial_without_a_result_stores_nothing(self):
        """@ac(WF-103:AC-03)  Through the command, were smoke ever to let one pass."""
        from bench import smoke
        floor_mod(self)
        real = smoke.check

        def check(task, jobs, *a, **kw):
            lines = real(task, jobs, *a, **kw)
            for path in (Path(jobs) / "t1" / "hidden").glob("*/*/result.json"):
                path.unlink()
            return lines

        with mock.patch.object(smoke, "check", check):
            self.check("a task's hash is not known")

    def test_the_benchmark_edited_during_the_floor_run(self):
        """@ac(WF-103:AC-03)"""
        mod = floor_mod(self)
        with mock.patch.object(mod, "setup", side_effect=itertools.chain(["before"], itertools.repeat("after"))):
            self.check("its trials do not match the key")

    def test_ab_trials_of_another_key_are_refused(self):
        """@ac(WF-103:AC-03)  A floor says nothing about trials of another model or task."""
        for other in ({"model": "another-model"}, {"checksum": "another"}):
            with self.subTest(other):
                w, code, _, err, jobs = first(self, [None] * 4 + [other] * 4)
                self.assertEqual((code, len(jobs), last_report(w)), (2, 8, None), err)
                self.assertIn("ab: refused: fingerprints differ in ", err)

    def test_ab_trials_of_another_key_than_a_cached_floors_are_refused(self):
        """@ac(WF-103:AC-03)"""
        w, code, _, err, _ = first(self, costs(1, 1, 1, 1))
        self.assertEqual(code, 0, err)
        code, _, err, jobs = again(self, w, [{"checksum": "another"}] * 4)
        self.assertEqual((code, len(jobs)), (2, 4), err)
        self.assertIn("ab: refused: fingerprints differ in task_hash", err)


if __name__ == "__main__":
    unittest.main()
