"""WF-101 AC-01: a quick run goes from refs to report unattended.  @ac(WF-101:AC-01)"""

import datetime
import unittest
from pathlib import Path
from unittest import mock

from bench_ab_support import (MODEL, SMOKE_AGENTS, ab_mod, aks, expected_report, harbor_calls,
                              model_calls, opt, records, rev, run, run_dirs, task_of, the_run,
                              world, argv)


class QuickRun(unittest.TestCase):
    def test_smoke_then_four_model_trials_then_the_report(self):
        """@ac(WF-101:AC-01)"""
        ab = ab_mod(self)
        w = world(self)
        code, out, err = run(self, w, argv(w))
        self.assertEqual(code, 0, err)
        calls = harbor_calls(w)
        smoke = [(task_of(c), opt(c, "-a")) for c in calls[:12]]
        self.assertEqual(smoke, [(t, a) for t in ("t1", "t2", "t3") for a in SMOKE_AGENTS])
        self.assertFalse(any(aks(c).get("mode") == "model" for c in calls[:12]))
        models = calls[12:]
        self.assertEqual(len(models), 4, models)
        self.assertEqual(models, model_calls(w))
        refs = {"a": rev(w.repo, "base"), "b": rev(w.repo, "head")}
        want = [(Path(t).name, refs[side]) for t, _, side in ab.schedule([w.suite / "t1", w.suite / "t2"], 1)]
        self.assertEqual([(task_of(c), aks(c)["ref"]) for c in models], want)
        run_dir = the_run(self, w)
        self.assertEqual((run_dir / "report.md").read_text(), expected_report(w, run_dir))
        from bench import compare
        comp = compare.compare(records(run_dir / "a" / "records.jsonl"), records(run_dir / "b" / "records.jsonl"))
        self.assertEqual([t.task for t in comp.tasks], ["t1", "t2"])

    def test_each_model_trial_carries_the_defaults_and_its_kwargs(self):
        """@ac(WF-101:AC-01)"""
        w = world(self, tasks=("t1", "t2"))
        code, _, err = run(self, w, argv(w))
        self.assertEqual(code, 0, err)
        for c in model_calls(w):
            self.assertEqual(opt(c, "-m"), MODEL)
            k = aks(c)
            self.assertEqual((k["mode"], k["auth"]), ("model", "subscription"))
            self.assertEqual(k["task_dir"], str((w.suite / task_of(c)).resolve()))
            self.assertEqual(opt(c, "-a"), "bench.harbor_agents.harness:HarnessAgent")
        run_dir = the_run(self, w)
        for side in ("a", "b"):
            for rec in records(run_dir / side / "records.jsonl"):
                self.assertEqual(rec["fingerprint"]["machine"], "unlabelled")

    def test_each_model_trial_has_its_own_jobs_folder(self):
        """@ac(WF-101:AC-01)  The run folder's layout: jobs/smoke/, then one folder per trial."""
        ab = ab_mod(self)
        w = world(self, tasks=("t1", "t2"))
        code, _, err = run(self, w, argv(w))
        self.assertEqual(code, 0, err)
        jobs = the_run(self, w) / "jobs"
        want = ["smoke"] + [f"{n:02d}-{s}-{t}-r{k}" for n, (t, k, s) in enumerate(ab.schedule(["t1", "t2"], 1), 1)]
        self.assertEqual(sorted(p.name for p in jobs.iterdir()), sorted(want))
        for name in want:
            self.assertTrue(any((jobs / name).rglob("result.json")), name)

    def test_the_machine_label_and_the_model_reach_the_header_records_and_argv(self):
        """@ac(WF-101:AC-01)"""
        ab_mod(self)
        for how in ("flag", "env"):
            with self.subTest(how):
                w = world(self, tasks=("t1",))
                extra = ["--model", "claude-opus-5-5"]
                if how == "flag":
                    extra += ["--machine", "lab-1"]
                else:
                    w.environ["BENCH_MACHINE"] = "lab-1"
                code, _, err = run(self, w, argv(w, "base", "head", "quick", *extra))
                self.assertEqual(code, 0, err)
                run_dir = the_run(self, w)
                for c in model_calls(w):
                    self.assertEqual(opt(c, "-m"), "claude-opus-5-5")
                for side in ("a", "b"):
                    for rec in records(run_dir / side / "records.jsonl"):
                        self.assertEqual(rec["fingerprint"]["machine"], "lab-1")
                self.assertEqual((run_dir / "report.md").read_text(),
                                 expected_report(w, run_dir, model="claude-opus-5-5", machine="lab-1"))

    def test_the_command_runs_as_a_script(self):
        """@ac(WF-101:AC-01)  `python3 bench/ab.py`, as the owner runs it, from any folder."""
        import subprocess
        import sys
        from bench_ab_support import ROOT
        p = subprocess.run([sys.executable, str(ROOT / "bench" / "ab.py"), "--help"], cwd="/",
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("--level", p.stdout)

    def test_a_taken_run_folder_name_gets_a_suffix(self):
        """@ac(WF-101:AC-01)"""
        ab = ab_mod(self)
        w = world(self, tasks=("t1",))
        fixed = datetime.datetime(2026, 12, 11, 12, 0, 0, tzinfo=datetime.timezone.utc)
        name = f"20261211T120000Z-{rev(w.repo, 'base')[:7]}-{rev(w.repo, 'head')[:7]}"
        (w.results / name).mkdir()
        with mock.patch.object(ab, "now", return_value=fixed):
            code, _, err = run(self, w, argv(w))
        self.assertEqual(code, 0, err)
        self.assertEqual([p.name for p in run_dirs(w)], [name, name + "-2"])
        self.assertTrue((w.results / (name + "-2") / "report.md").is_file())

    def test_records_are_written_only_after_every_trial(self):
        """@ac(WF-101:AC-01)  WF-100 FU-2: record.write after the last Harbor process."""
        ab_mod(self)
        from bench import record
        w = world(self, tasks=("t1", "t2"))
        real = record.write
        seen = []

        def spy(*args, **kwargs):
            seen.append(len(model_calls(w)))
            return real(*args, **kwargs)

        with mock.patch.object(record, "write", side_effect=spy):
            code, _, err = run(self, w, argv(w))
        self.assertEqual(code, 0, err)
        self.assertEqual(seen, [4, 4])


if __name__ == "__main__":
    unittest.main()
