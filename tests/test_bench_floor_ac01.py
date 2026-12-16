"""WF-103 AC-01: with no cached floor, the base runs against itself and the floor is stored."""

import datetime
import hashlib
import json
import subprocess
import unittest
from unittest import mock

from bench_ab_support import GIT, MODEL, TIP, TOKENS, ab_mod, aks, argv, env_records, model_calls, opt, rev, run, the_run, world
from bench_floor_support import FLOOR, QUICK, again, costs, entries, entry, first, floor_line, floor_mod, last_report, verdict, warnings
from bench_support import record_set
from bench import record, smoke

TOKEN = "sk-ant-oat01-" + "A1b2C3d4" * 4


class Stored(unittest.TestCase):
    def test_the_base_runs_against_itself_first(self):
        """@ac(WF-103:AC-01)"""
        ab = ab_mod(self)
        at = datetime.datetime(2026, 5, 6, 7, 8, 9, tzinfo=datetime.timezone.utc)
        with mock.patch.object(ab, "now", lambda: at):
            w, code, out, err, jobs = first(self, costs(0.50, 0.90, 0.30, 0.50, 1, 1, 1, 1))
        self.assertEqual(code, 0, err)
        self.assertEqual(jobs, FLOOR + QUICK)
        base, head = rev(w.repo, "base"), rev(w.repo, TIP)
        calls = model_calls(w)
        self.assertEqual([aks(c)["ref"] for c in calls], [base] * 4 + [base, head, head, base])
        for call in calls:
            self.assertEqual((opt(call, "-m"), aks(call)["auth"], aks(call)["cost_cap"]), (MODEL, "subscription", "8.0"))
        path, got = entry(self, w)
        self.assertEqual(set(got), {"key", "computed_at", "pairs", "floor"})
        self.assertEqual((got["pairs"], got["computed_at"]), (2, "2026-05-06T07:08:09Z"))
        self.assertEqual(set(got["floor"]), set(record.MEASURES))
        self.assertAlmostEqual(got["floor"]["cost_usd"], 0.40)  # the interval is [-0.20, 0.40]
        self.assertEqual(got["floor"]["pass"], 0)
        self.assertIsNone(got["floor"]["tokens"])  # no trial reported any
        self.assertEqual([line for line in out.splitlines() if line.startswith("floor ")],
                         ["floor 01 a t1 r1: reward 1.0", "floor 02 b t1 r1: reward 1.0",
                          "floor 03 b t2 r1: reward 1.0", "floor 04 a t2 r1: reward 1.0"])
        for side in ("a", "b"):
            self.assertTrue((the_run(self, w) / "floor" / side / "records.jsonl").is_file(), side)

    def test_the_floor_is_the_larger_end_also_when_it_is_the_lower_one(self):
        """@ac(WF-103:AC-01)  The interval is [-0.40, -0.10]."""
        w, code, _, err, _ = first(self, costs(0.50, 0.10, 0.40, 0.50))
        self.assertEqual(code, 0, err)
        self.assertAlmostEqual(entry(self, w)[1]["floor"]["cost_usd"], 0.40)

    def test_a_floor_too_large_to_be_a_number_is_none(self):
        """@ac(WF-103:AC-01)  An agent writes some of the measures: they cannot make the entry unreadable."""
        mod = floor_mod(self)
        a = record_set("A", cost_usd=lambda task, _: -1.7e308 if task == "t1" else 0.0)
        b = record_set("A", cost_usd=lambda task, _: 1.7e308 if task == "t1" else 0.0)
        self.assertIsNone(mod.measure(a, b, "2026-01-02T03:04:05Z").values["cost_usd"])

    def test_the_stored_file_is_readable_by_others(self):
        """@ac(WF-103:AC-01)"""
        w, code, _, err, _ = first(self, tasks=("t1",))
        self.assertEqual(code, 0, err)
        self.assertEqual(entry(self, w)[0].stat().st_mode & 0o777, 0o644)

    def test_the_key_holds_everything_that_shapes_a_trial(self):
        """@ac(WF-103:AC-01)"""
        mod = floor_mod(self)
        w, code, _, err, _ = first(self, [], "--machine", "lab-1", "--trial-cap", "5")
        self.assertEqual(code, 0, err)
        path, got = entry(self, w)
        base = rev(w.repo, "base")
        self.assertEqual(got["key"], {
            "base": base, "model": MODEL, "harbor_version": "0.28.0", "machine": "lab-1",
            "tasks": {"t1": "sum-t1", "t2": "sum-t2"}, "repeats": 1, "trial_cap": 5.0, "setup": mod.setup()})
        digest = hashlib.sha256(json.dumps(got["key"], sort_keys=True).encode()).hexdigest()
        self.assertEqual(path.name, f"{base[:7]}-{digest[:12]}.json")

    def test_full_runs_every_task_three_times_against_itself(self):
        """@ac(WF-103:AC-01)"""
        w, code, _, err, jobs = first(self, level="full")
        self.assertEqual(code, 0, err)
        self.assertEqual([j.startswith("floor-") for j in jobs], [True] * 12 + [False] * 12)
        self.assertEqual(entry(self, w)[1]["pairs"], 6)

    def test_smoke_has_no_floor(self):
        """@ac(WF-103:AC-01)"""
        w, code, _, err, jobs = first(self, level="smoke")
        self.assertEqual((code, jobs, entries(w)), (0, [], []), err)

    def test_without_the_flag_it_is_under_the_results(self):
        """@ac(WF-103:AC-01)"""
        floor_mod(self)
        w = world(self, tasks=("t1",))
        w.plant = False
        args = argv(w)
        at = args.index("--floors")
        code, _, err = run(self, w, args[:at] + args[at + 2:])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(list((w.results / "floors").iterdir())), 1)


class Interrupted(unittest.TestCase):
    def stop_at(self, job):
        """A run that gets Ctrl-C when the model trial ``job`` is due."""
        floor_mod(self)
        real = smoke.run_trial

        def run_trial(task, agent, jobs_dir, *a, **kw):
            if jobs_dir.name == job:
                raise KeyboardInterrupt
            return real(task, agent, jobs_dir, *a, **kw)

        w = world(self, tasks=("t1", "t2"))
        with mock.patch.object(smoke, "run_trial", run_trial), self.assertRaises(KeyboardInterrupt):
            again(self, w)
        return w

    def test_during_the_ab_trials_the_floor_is_already_stored(self):
        """@ac(WF-103:AC-01)"""
        entry(self, self.stop_at(QUICK[0]))

    def test_during_the_floor_run_nothing_is_stored(self):
        """@ac(WF-103:AC-01)"""
        self.assertEqual(entries(self.stop_at(FLOOR[3])), [])


class Credential(unittest.TestCase):
    def check(self, code_wanted, outcomes):
        """The floor trials get the run's credential only, and what they echo is scrubbed."""
        floor_mod(self)
        w = world(self, tasks=("t1",))
        w.environ["FAKE_HARBOR_ECHO"] = "1"
        code, out, err, jobs = again(self, w, outcomes)
        self.assertEqual(code, code_wanted, err)
        given = [r["vars"] for r in env_records(w) if r["mode"] == "model"]
        self.assertEqual(given, [{**dict.fromkeys(TOKENS), "CLAUDE_CODE_OAUTH_TOKEN": TOKENS["CLAUDE_CODE_OAUTH_TOKEN"]}]
                         * len(jobs))
        echoed = [p for p in the_run(self, w).rglob("echo.txt") if "floor-" in str(p)]
        self.assertEqual(len(echoed), 2)
        for value in TOKENS.values():
            self.assertNotIn(value, out + err)
            for path in [*w.results.rglob("*"), *w.floors.rglob("*")]:
                self.assertNotIn(value, path.name)
                if path.is_file():
                    self.assertNotIn(value.encode(), path.read_bytes(), path)

    def test_after_a_run(self):
        """@ac(WF-103:AC-01)"""
        self.check(0, [])

    def test_after_a_floor_run_that_is_refused(self):
        """@ac(WF-103:AC-01)"""
        self.check(2, [{"model": "another-model"}])


class NotStored(unittest.TestCase):
    def test_a_folder_that_cannot_be_written(self):
        """@ac(WF-103:AC-01)  The floor is used all the same."""
        floor_mod(self)
        w = world(self, tasks=("t1", "t2"))
        w.floors.write_text("a file")
        code, _, err, jobs = again(self, w, costs(0.50, 0.90, 0.30, 0.50, 0.50, 0.40, 0.40, 0.50))
        self.assertEqual((code, len(jobs)), (0, 8), err)
        self.assertEqual(len(warnings(err)), 1, err)
        self.assertEqual(w.floors.read_text(), "a file")
        self.assertIn("\n- cost_usd: 0.40\n", last_report(w))
        self.assertEqual(verdict(self, last_report(w), "cost_usd"), "no difference")  # a floor of 0 says better
        self.assertTrue(floor_line(last_report(w)).endswith("not stored: it could not be written."))

    def refused(self, secret, *extra, checks=None):
        w, code, _, err, jobs = first(self, [], *extra, checks=checks)
        self.assertEqual((code, len(jobs), entries(w)), (0, 8, []), err)
        self.assertEqual(len(warnings(err)), 1, err)
        self.assertNotIn(secret, err)
        self.assertTrue(floor_line(last_report(w)).endswith("not stored: it holds a credential."), last_report(w))

    def test_a_token_in_the_machine_label(self):
        """@ac(WF-103:AC-01)  Since WF-110 such a run does not start."""
        for secret in (TOKENS["CLAUDE_CODE_OAUTH_TOKEN"], TOKEN):
            with self.subTest(secret[:6]):
                w, code, _, err, jobs = first(self, [], "--machine", f"lab {secret}")
                self.assertEqual((code, jobs, entries(w)), (2, [], []), err)
                self.assertNotIn(secret, err)

    def test_a_token_in_a_tasks_hash(self):
        """@ac(WF-103:AC-01)  The records were redacted, so they differ from the key too."""
        for secret in (TOKENS["CLAUDE_CODE_OAUTH_TOKEN"], TOKEN):
            with self.subTest(secret[:6]):
                self.refused(secret, checks={"t1:checksum": secret})

    def test_a_token_in_the_bases_name_is_in_no_file(self):
        """@ac(WF-103:AC-01)"""
        floor_mod(self)
        w = world(self, tasks=("t1",))
        subprocess.run([*GIT, "-C", str(w.repo), "branch", TOKEN, "base"], check=True)
        code, _, err, _ = again(self, w, base=TOKEN)
        self.assertEqual((code, warnings(err)), (0, []), err)
        path, _ = entry(self, w)
        self.assertNotIn(TOKEN, path.name + path.read_text())


if __name__ == "__main__":
    unittest.main()
