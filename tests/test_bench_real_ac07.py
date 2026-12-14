"""WF-126 AC-07: the first real quick run records cost and tokens, and at least one of its trials
completes the ticket. ``QuickRun`` reads the results folder named by BENCH_QUICK_RUN (the hand run
of `bench/ab.py v1.0 <head> --level quick --local`) and the exit.txt written beside its records from the
`h quiet` result. The other classes always run: the trial's limits, and the setup a ticket needs
(`work/handoffs/harness/evidence/WF-126/setup-gaps/README.md`)."""

import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from bench_harness_support import STEPS, RecordingEnv, run_steps, scratch_install, trial_mod
from bench_real_support import ROOT, TASK, require_model

#: Beyond the template's own default list: what an unattended loop and its tests run.
EXTRA_COMMANDS = ["git remote", "git rev-parse", "git rebase", "git push", "python3 -m unittest"]


class TrialLimits(unittest.TestCase):
    def test_a_trial_has_time_for_a_ticket_cycle_and_harbor_outlasts_its_phases(self):
        """@ac(WF-126:AC-07)"""
        from bench import smoke
        for task in sorted((ROOT / "bench" / "tasks").glob("*/task.toml")):
            conf = tomllib.loads(task.read_text())
            agent = conf["agent"]["timeout_sec"]
            phases = agent + conf["verifier"]["timeout_sec"] + conf["environment"]["build_timeout_sec"]
            with self.subTest(task=task.parent.name):
                self.assertGreaterEqual(agent, 3600)  # an hour a trial: quick is two, under 2 h (NFR-91-05)
                self.assertGreater(smoke.TRIAL_TIMEOUT, phases)


class InstalledTask(unittest.TestCase):
    """The practice project with the harness installed in it, as a trial installs it."""

    def setUp(self):
        self.repo = scratch_install(self)

    def harness(self, code, *args):
        """``out`` as ``code`` leaves it, run on the installed harness with its ``cfg`` loaded."""
        script = ("import json, sys; from pathlib import Path; from core.records import config; "
                  f"cfg = config.load(Path.cwd()); {code}; print(json.dumps(out))")
        p = subprocess.run([sys.executable, "-c", script, *args], cwd=self.repo, text=True,
                           capture_output=True, env={**os.environ, "PYTHONPATH": ".harness/bin"})
        self.assertEqual(p.returncode, 0, p.stderr[-600:])
        return json.loads(p.stdout)

    def test_the_agent_may_run_the_loops_commands_and_the_denials_stay(self):
        """@ac(WF-126:AC-07)"""
        perms = json.loads((self.repo / ".claude" / "settings.json").read_text())["permissions"]
        default = tomllib.loads((ROOT / "template" / ".harness" / "config.toml").read_text())["permissions"]["allow"]
        expected = ["python3 .harness/bin/h", *default, *EXTRA_COMMANDS]
        self.assertEqual(sorted(perms["allow"]), sorted(f"Bash({c}:*)" for c in expected))  # and nothing broader
        for command in ("git push --force", "git reset --hard", "gh pr merge"):
            with self.subTest(denied=command):
                self.assertIn(f"Bash({command}:*)", perms["deny"])

    def test_g0b_selects_the_tests_folder_and_the_gates_run_its_tests(self):
        """@ac(WF-126:AC-07)"""
        for changed in ("wordfreq.py", "tests/test_wordfreq.py"):
            with self.subTest(changed=changed):
                self.assertEqual(self.harness("from commands.gates import gate; "
                                              "out = gate.area_dirs(cfg, sys.argv[1:])", changed), [["tests"], []])
        conf = tomllib.loads((TASK / "harness.toml").read_text())
        for command in (conf["gates"]["area"].replace("{area_dirs}", str(self.repo / "tests")),
                        *conf["gates"]["full"], conf["ac"]["run"].replace("{files}", "tests/test_wordfreq.py")):
            with self.subTest(command=command):
                self.assertNotIn("{", command)
                p = subprocess.run(command, shell=True, cwd=self.repo, capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr[-600:])
                self.assertIn("Ran 2 tests", p.stderr)

    def test_the_harness_knows_the_tests_folder_from_the_code(self):
        """@ac(WF-126:AC-07)"""
        conf = tomllib.loads((TASK / "harness.toml").read_text())
        for globs, expected in ((conf["paths"]["test_globs"], [True, False]),  # else G0 finds no test
                                (conf["areas"]["app"]["paths"], [True, True])):
            with self.subTest(globs=globs):
                self.assertEqual(self.harness(
                    "from core.tools import globs; "
                    "out = [bool(globs.matches_any(p, sys.argv[1:])) for p in ('tests/test_wordfreq.py', 'wordfreq.py')]",
                    *globs), expected)

    def test_the_task_names_the_tests_where_they_are(self):
        """@ac(WF-126:AC-07)"""
        self.assertTrue((self.repo / "tests" / "test_wordfreq.py").is_file())
        self.assertEqual([p.name for p in self.repo.glob("test_*.py")], [])
        for name in ("instruction.md", "human.toml"):
            with self.subTest(file=name):
                text = (TASK / name).read_text()
                self.assertIn("tests/test_wordfreq.py", text)
                self.assertNotIn("test_wordfreq.py", text.replace("tests/test_wordfreq.py", ""))


class TrialRepository(unittest.TestCase):
    def test_the_agent_can_fetch_push_and_author_a_commit(self):
        """@ac(WF-126:AC-07)"""
        mod = trial_mod(self)
        origin = getattr(mod, "ORIGIN", None)
        self.assertIsNotNone(origin, "harness_trial names no ORIGIN")
        env = RecordingEnv()
        _, error = run_steps(self, env)
        self.assertIsNone(error)
        commands = [c[1] for c in env.execs()]
        tmp = tempfile.TemporaryDirectory(prefix="wf126-origin-")
        self.addCleanup(tmp.cleanup)
        app, bare = Path(tmp.name) / "app", Path(tmp.name) / "origin.git"
        (app / "work" / "tickets").mkdir(parents=True)
        (app / "README.md").write_text("start\n")
        # No identity but the repository's own: no global, system or environment one.
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "EMAIL"))}
        clean.update(HOME=tmp.name, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
                     GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="user.useConfigOnly", GIT_CONFIG_VALUE_0="true")

        def sh(command):
            p = subprocess.run(command, shell=True, cwd=app, env=clean, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, f"{command}: {p.stderr}")
            return p.stdout.strip()

        for step in ("start", "ticket"):  # the trial's own commands, on this host's git
            if step == "ticket":
                (app / "work" / "tickets" / "BENCH-1.md").write_text("the ticket\n")
            found = [c for c in commands if STEPS[step] in c]
            self.assertEqual(len(found), 1, step)
            sh(found[0].replace(origin, str(bare)))
        sh("git fetch origin && git switch -q main && git pull -q --ff-only")
        self.assertEqual(sh("git rev-parse origin/main"), sh("git rev-parse HEAD"))
        sh("git switch -q -c bench-1 && git commit -q --allow-empty -m change && git push -q -u origin bench-1")
        self.assertEqual(sh("git log -1 --format='%an <%ae>'"), "bench <bench@localhost>")
        self.assertEqual(sh(f"git --git-dir={bare} rev-parse bench-1"), sh("git rev-parse HEAD"))


class QuickRun(unittest.TestCase):
    def folder(self):
        require_model(self)
        name = os.environ.get("BENCH_QUICK_RUN")
        if not name:
            if os.environ.get("BENCH_REQUIRE_MODEL") == "1":
                self.fail("BENCH_REQUIRE_MODEL=1 and no BENCH_QUICK_RUN folder")
            raise unittest.SkipTest("BENCH_QUICK_RUN names no results folder")
        path = Path(name)
        self.assertTrue(path.is_dir(), path)
        return path

    def test_the_quick_run_exited_0_and_every_record_has_cost_and_tokens(self):
        """@ac(WF-126:AC-07)"""
        run = self.folder()
        from bench import ab
        with self.subTest("exit code"):
            self.assertEqual((run / "exit.txt").read_text().strip(), "0")
        tasks, repeats = ab.LEVELS["quick"]
        completed, pairs = [], {}  # the run's own tasks: the suite may have grown since (WF-104)
        for side in ("a", "b"):
            records = [json.loads(ln) for ln in (run / side / "records.jsonl").read_text().splitlines() if ln.strip()]
            with self.subTest(side=side, clause="count"):
                pairs[side] = sorted((r["task"], r["repeat"]) for r in records)
                self.assertEqual(len(set(pairs[side])), len(records), "a (task, repeat) twice")
                self.assertTrue(1 <= len(records) <= tasks * repeats, len(records))
            completed += [r["measures"].get("completed") for r in records]
            for r in records:
                for measure in ("cost_usd", "tokens"):
                    with self.subTest(side=side, measure=measure):
                        value = r["measures"].get(measure)
                        self.assertIsInstance(value, (int, float), (side, measure))
                        self.assertGreater(value, 0, (side, measure))
        with self.subTest("both sides ran the same tasks"):
            self.assertEqual(pairs["a"], pairs["b"])
        with self.subTest("a trial completed the ticket"):  # else the run measured failed starts
            self.assertIn(True, completed)
        report = (run / "report.md").read_text()
        for measure in ("cost_usd", "tokens"):
            with self.subTest(report=measure):
                rows = [ln for ln in report.splitlines() if ln.startswith(f"| {measure} |")]
                self.assertEqual(len(rows), 1, measure)
                self.assertTrue(rows[0].rstrip().endswith("| none |"), rows[0])


if __name__ == "__main__":
    unittest.main()
