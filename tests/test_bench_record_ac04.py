"""WF-100 AC-04: no credential reaches results (security invariant).  @ac(WF-100:AC-04)

The value is outside every known token format (AC-06 covers the formats), so only the
environment's value can remove it. Every file is read directly (``walk_bytes``), never through
``scrub``'s return."""

import copy
import json
import os
import stat
import unittest

from bench_record_support import RESULT, holding, task, tmpdir, trial, walk_bytes, write

V = "Zq9xW4vLm2Pb8RtY6nHc3KdF7sJg5QaE1uXo0iTw"  # 40 characters, no known format
ENVIRON = {"CLAUDE_CODE_OAUTH_TOKEN": V}


class NothingSurvives(unittest.TestCase):
    def setUp(self):
        self.results = tmpdir(self, "wf100-results-")
        root = self.results / "jobs" / "job1"
        result = copy.deepcopy(RESULT)
        result["exception_info"] = {"exception_type": "StepError",
                                    "exception_message": f"install: exit 1: token={V}",
                                    "exception_traceback": f"Traceback\nStepError: {V}",
                                    "occurred_at": "2026-12-11T10:00:00"}
        one = trial(root, name="t1", result=result)
        two = trial(root, name="t2", result='{"exception_info": {"exception_message": "' + V + '"')
        self.channels = {
            "transcript": one / "agent" / "claude.txt",
            "log": one / "agent" / "setup" / "stdout.txt",
            "env dump": one / "agent" / "env.txt",
            "exception.txt": one / "exception.txt",
            "harness.json": one / "agent" / "harness.json",
            "signals.jsonl": one / "agent" / "signals.jsonl",
            "results root": self.results / "job.log",
            "dotfile": one / "agent" / ".claude" / "session.jsonl",
            "deep, no extension": one / "agent" / "a" / "b" / "notes",
            "not UTF-8": one / "agent" / "raw.bin",
            "read-only": one / "agent" / "ro.txt",
        }
        texts = {"transcript": f"assistant: using {V}\n", "log": f"export X={V}\n",
                 "env dump": f"HOME=/root\nCLAUDE_CODE_OAUTH_TOKEN={V}\nPATH=/bin\n",
                 "exception.txt": f"Traceback\nStepError: install: exit 1: {V}\n",
                 "results root": f"job started with {V}\n", "dotfile": json.dumps({"t": V}) + "\n",
                 "deep, no extension": V}
        for name, text in texts.items():
            path = self.channels[name]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        harness = json.loads(self.channels["harness.json"].read_text())
        harness["commit"] = V
        self.channels["harness.json"].write_text(json.dumps(harness))
        with self.channels["signals.jsonl"].open("a") as f:
            f.write(json.dumps({"id": "x1", "at": "2026-12-11T10:00:00+00:00", "type": "abort",
                                "ticket": "BENCH-1", "detail": {"reason": V}}) + "\n")
        self.channels["not UTF-8"].write_bytes(b"\xff\xfe\x80" + V.encode() + b"\xc3\x28\xff")
        self.channels["read-only"].write_text(f"ro {V}\n")
        os.chmod(self.channels["read-only"], 0o444)
        self.addCleanup(os.chmod, self.channels["read-only"], 0o644)
        t = task(tmpdir(self))
        self.trials = [(one, t, 1), (two, t, 1)]

    def test_the_value_was_planted_in_every_channel(self):
        planted = holding(self.results, V)
        for name, path in self.channels.items():
            self.assertIn(path.relative_to(self.results).as_posix(), planted, name)

    def test_no_file_under_results_holds_the_value(self):
        records = write(self, self.results, self.trials, ENVIRON)
        self.assertEqual(holding(self.results, V), [])
        lines = [l for l in records.read_text().splitlines() if l.strip()]
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertIsInstance(json.loads(line), dict)
        files, _ = walk_bytes(self.results)
        self.assertIn(records.relative_to(self.results).as_posix(), files)

    def test_every_channel_is_rewritten_not_removed(self):
        write(self, self.results, self.trials, ENVIRON)
        files, _ = walk_bytes(self.results)
        for name, path in self.channels.items():
            rel = path.relative_to(self.results).as_posix()
            self.assertIn(rel, files, f"{name} is gone")
            self.assertIn(b"[REDACTED]", files[rel], f"{name} holds no marker")

    @unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid() != 0, "root writes 0444 files anyway")
    def test_a_read_only_file_keeps_its_mode(self):
        write(self, self.results, self.trials, ENVIRON)
        self.assertNotIn(V.encode(), self.channels["read-only"].read_bytes())
        self.assertEqual(stat.S_IMODE(os.lstat(self.channels["read-only"]).st_mode), 0o444)



OAT = "sk-ant-oat01-" + "Qw3_eR6-tY9uI2oP5aS8dF1gH4jK7lZ0xC3vB6nM9"


class HardChannels(unittest.TestCase):
    """G2 security review: what a plain rewrite or walk misses."""

    def setUp(self):
        self.results = tmpdir(self, "wf100-results-")
        self.one = trial(self.results, name="t1")
        self.trials = [(self.one, task(tmpdir(self)), 1)]

    @unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid() != 0, "root lists a 0o000 folder anyway")
    def test_a_folder_that_cannot_be_listed_fails_the_write(self):
        locked = self.one / "agent" / ".root-only"
        locked.mkdir()
        (locked / "session.jsonl").write_text(f"token {V}\n")
        os.chmod(locked, 0o000)
        self.addCleanup(os.chmod, locked, 0o755)
        error = copy.deepcopy(RESULT)
        error["exception_info"] = {"exception_message": f"boom {V}"}
        (self.one / "result.json").write_text(json.dumps(error))
        with self.assertRaises(OSError):
            write(self, self.results, self.trials, ENVIRON)
        records = self.results / "records.jsonl"
        if records.exists():
            self.assertNotIn(V.encode(), records.read_bytes(), "the record was written in clear")

    def test_names_are_redacted(self):
        (self.one / "agent" / f"log-{V}.txt").write_text("x\n")
        (self.one / "agent" / f"cache-{OAT}").mkdir()
        (self.one / "agent" / f"cache-{OAT}" / "f").write_text("y\n")
        write(self, self.results, self.trials, ENVIRON)
        names = [p.name for p in self.results.rglob("*")]
        self.assertFalse([n for n in names if V in n or "sk-ant-" in n], names)
        files, _ = walk_bytes(self.results)
        self.assertIn(b"x\n", files.values())
        self.assertIn(b"y\n", files.values())

    def test_a_hard_link_to_an_outside_file_is_not_written_through(self):
        outside = tmpdir(self) / "creds.txt"
        outside.write_text(f"token {V}\n")
        before = outside.read_bytes()
        os.link(outside, self.one / "agent" / "linked.txt")
        write(self, self.results, self.trials, ENVIRON)
        self.assertEqual(outside.read_bytes(), before)
        self.assertEqual(holding(self.results, V), [])

    def test_the_scrub_runs_even_when_a_record_cannot_be_built(self):
        from unittest import mock

        (self.one / "agent" / "claude.txt").write_text(f"saw {V}\n")
        mod = __import__("bench.record", fromlist=["build"])
        with mock.patch.object(mod, "build", side_effect=RuntimeError("cannot build")):
            with self.assertRaises(RuntimeError):
                write(self, self.results, self.trials, ENVIRON)
        self.assertEqual(holding(self.results, V), [])



class HostileEntries(unittest.TestCase):
    """G2 security re-review: what the agent can leave in the mounted folders, and error text."""

    def setUp(self):
        self.results = tmpdir(self, "wf100-results-")
        self.one = trial(self.results, name="t1")
        self.trials = [(self.one, task(tmpdir(self)), 1)]

    def test_a_named_pipe_does_not_hang_the_write(self):
        import threading
        os.mkfifo(self.one / "agent" / "pipe")
        (self.one / "agent" / "claude.txt").write_text(f"saw {V}\n")
        done = []
        worker = threading.Thread(target=lambda: done.append(write(self, self.results, self.trials, ENVIRON)),
                                  daemon=True)
        worker.start()
        worker.join(20)
        self.assertFalse(worker.is_alive(), "write hung on a named pipe")
        self.assertTrue(done)
        self.assertEqual(holding(self.results, V), [])

    @unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid() != 0, "root lists a 0o000 folder anyway")
    def test_an_error_never_carries_a_secret_in_a_path(self):
        locked = self.one / "agent" / f"dir-{V}"
        locked.mkdir()
        os.chmod(locked, 0o000)
        self.addCleanup(os.chmod, locked, 0o755)
        with self.assertRaises(OSError) as caught:
            write(self, self.results, self.trials, ENVIRON)
        self.assertNotIn(V, str(caught.exception))
        self.assertNotIn(V, str(caught.exception.filename or ""))

    def test_a_name_clash_never_carries_a_secret_in_its_text(self):
        parent = self.one / "agent" / f"p-{V}"
        parent.mkdir()
        (parent / f"x{V}").write_text("a\n")
        (parent / "x[REDACTED]").write_text("b\n")
        with self.assertRaises(OSError) as caught:
            write(self, self.results, self.trials, ENVIRON)
        self.assertNotIn(V, str(caught.exception))



class RecordsFile(unittest.TestCase):
    """Cross-family review F-01: records.jsonl is never written through a link."""

    def _results(self):
        results = tmpdir(self, "wf100-results-")
        one = trial(results, name="t1")
        return results, [(one, task(tmpdir(self)), 1)]

    def test_a_planted_link_at_the_records_file_is_replaced(self):
        results, trials = self._results()
        victim = tmpdir(self) / "host.txt"
        victim.write_text("host file\n")
        os.symlink(victim, results / "records.jsonl")
        write(self, results, trials, ENVIRON)
        self.assertEqual(victim.read_text(), "host file\n")
        self.assertTrue((results / "records.jsonl").is_file())
        self.assertFalse((results / "records.jsonl").is_symlink())

    def test_a_hard_link_at_the_records_file_is_not_written_through(self):
        results, trials = self._results()
        victim = tmpdir(self) / "host.txt"
        victim.write_text("host file\n")
        os.link(victim, results / "records.jsonl")
        write(self, results, trials, ENVIRON)
        self.assertEqual(victim.read_text(), "host file\n")


if __name__ == "__main__":
    unittest.main()
