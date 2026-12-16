"""WF-110 AC-07: no label, no run.  @ac(WF-110:AC-07)"""

import datetime
import json
import re
import subprocess
import unittest
from unittest import mock

from bench_ab_support import GIT, HOST, TIP, TOKENS, USER, ab_mod, harbor_calls, records, run_dirs, tool_records
from bench_bad_support import NAME, TASK, bad, bad_world, good
from bench_commit_support import (HOME, branch_of, calls, clock, commit_world, finished, git, publish_mod, results_branches, tree,
                                  with_origin)

ANT = "sk-" + "ant-" + "Ab3_-" * 4


class Labels(unittest.TestCase):
    def world(self, flag=None, env=None, local=None, everywhere=None):
        """A world whose label is set in each of these places; and the command line's part of it."""
        w = commit_world(self)
        w.plant = False  # a floor's key holds the label, and one with a token is not stored
        del w.environ["BENCH_MACHINE"]
        if env is not None:
            w.environ["BENCH_MACHINE"] = env
        if local is not None:
            git(w.repo, "config", "--local", "bench.machine", local)
        if everywhere is not None:
            subprocess.run(["git", "config", "-f", str(w.gitconfig), "bench.machine", everywhere], check=True)
        return w, [] if flag is None else ["--machine", flag]

    def refused(self, *said, secret=None, level="quick", local=False, base="base", head=TIP, w=None, extra=(), **places):
        if w is None:
            w, extra = self.world(**places)
        code, out, err, folder = finished(self, w, *extra, level=level, local=local, base=base, head=head)
        self.assertEqual((code, out, folder), (2, "", None), err)
        self.assertTrue(err.startswith("ab: refused: "), err)
        self.assertEqual((harbor_calls(w), tool_records(w, "docker"), run_dirs(w)), ([], [], []))
        for text in said:
            self.assertIn(text, err)
        if secret:
            self.assertNotIn(secret, err)

    def test_none(self):
        """@ac(WF-110:AC-07)  At every level, and for a run that stays local."""
        for level in ("smoke", "quick", "full"):
            for local in (False, True):
                with self.subTest(level, local=local):
                    self.refused("machine", "git config bench.machine", level=level, local=local)

    def test_empty_blank_or_only_for_every_repository(self):
        """@ac(WF-110:AC-07)"""
        for places in ({"flag": ""}, {"flag": " "}, {"env": ""}, {"env": " \t"}, {"local": ""}, {"local": "  "},
                       {"everywhere": "lab-1"}):
            with self.subTest(places):
                self.refused("git config bench.machine", **places)

    def test_set(self):
        """@ac(WF-110:AC-07)  The flag wins, then the variable."""
        for want, places in (("one", {"flag": "one"}), ("two", {"env": "two"}), ("three", {"local": "three"}),
                             ("one", {"flag": "one", "env": "two", "local": "three"}), ("two", {"env": "two", "local": "three"}),
                             ("four", {"env": " ", "local": " four "}), ("x" * 40, {"flag": "x" * 40}), ("sala é 2", {"flag": "sala é 2"})):
            with self.subTest(places):
                w, extra = self.world(**places)
                code, _, err, folder = finished(self, w, *extra)
                self.assertEqual((code, err), (0, ""))
                self.assertEqual({r["fingerprint"]["machine"] for r in records(folder / "a" / "records.jsonl")}, {want})
                self.assertEqual(json.loads((folder / "manifest.json").read_text())["machine"], want)

    def test_another_repository_in_the_environment(self):
        """@ac(WF-110:AC-07)  The label is this repository's, as the commit is: another one's is none."""
        w, extra = self.world()
        elsewhere = w.tmp / "elsewhere"
        subprocess.run(["git", "init", "-q", str(elsewhere)], check=True)
        git(elsewhere, "config", "--local", "bench.machine", "theirs")
        w.environ["GIT_DIR"] = str(elsewhere / ".git")
        self.refused("git config bench.machine", w=w, extra=extra)

    def test_a_label_that_gives_something_away(self):
        """@ac(WF-110:AC-07)"""
        for kind, label in (("the host name", HOST), ("the host name", "ThinkPad"), ("the host name", "my thinkpad 2"),
                            ("the username", USER), ("the username", f"{USER}-pc"), ("the home path", f"at {HOME}"),
                            ("a token value", TOKENS["ANTHROPIC_API_KEY"]), ("a token format", ANT)):
            for local in (False, True):
                with self.subTest(label, local=local):
                    self.refused(kind, "machine", secret=label, flag=label, local=local)

    def test_a_label_that_is_no_short_line(self):
        """@ac(WF-110:AC-07)"""
        for label in ("x" * 41, "a\nb", "a\x1b[31mb", "a‮b"):
            with self.subTest(repr(label)):
                self.refused("machine", secret=label, flag=label)
        for label in ("\nlab-1", "lab-1\t", "lab-1\r\n"):  # also at its ends, wherever it is set
            for place in ("flag", "env", "local"):
                with self.subTest(repr(label), place=place):
                    self.refused("machine", secret="lab-1", **{place: label})


class KnownWords(unittest.TestCase):
    def refused(self, w, *said, **kw):
        Labels.refused(self, *said, "--local", w=w, **kw)

    def test_a_ref_a_task_or_a_variant_that_gives_something_away(self):
        """@ac(WF-110:AC-07)  Its data could not be committed after the trials are paid for."""
        for place, ref in {"base": "base", "head": TIP}.items():
            with self.subTest(place):
                w = commit_world(self)
                subprocess.run([*GIT, "-C", str(w.repo), "branch", f"{USER}/x", ref], check=True)
                self.refused(w, "the username", secret=f"{USER}/x", **{place: f"{USER}/x"})
                code, _, err, _ = finished(self, w, local=True, **{place: f"{USER}/x"})
                self.assertEqual(code, 0, err)
                code, _, err, _ = finished(self, w, level="smoke", **{place: f"{USER}/x"})
                self.assertEqual(code, 0, err)
        with self.subTest("a task"):
            self.refused(commit_world(self, tasks=(f"{USER}-task",)), "the username", secret=f"{USER}-task")
        with self.subTest("a task that quick does not run"):
            w = commit_world(self, tasks=("a", "b", f"{USER}-task"))
            code, _, err, folder = finished(self, w)
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(results_branches(w.origin), [branch_of(folder)])
        with self.subTest("a task that a variant run leaves out"):
            w = bad_world(self, tasks=(TASK, f"{USER}-task"))
            publish_mod(self)
            with_origin(self, w)
            code, _, err, folder = finished(self, w, level="full", head=f"variant:{NAME}")
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(results_branches(w.origin), [branch_of(folder)])
        with self.subTest("a variant"):
            w = bad_world(self)
            publish_mod(self)
            with_origin(self, w)
            variants = w.repo / "bench" / "variants"
            (variants / f"{NAME}.patch").rename(variants / f"{USER}-rule.patch")
            self.refused(w, "the username", head=f"variant:{USER}-rule", level="full", secret=f"{USER}-rule")

    def shared(self, *runs):
        """The words that the committed files, the branch's name, and the title and text of the PR have in all ``runs``."""
        found = []
        for w, folder in runs:
            self.assertEqual(results_branches(w.origin), [branch_of(folder)])
            asked = calls(w, "gh", "pr", "create")[-1]["argv"]
            text = b"\n".join(tree(w.origin, branch_of(folder)).values()).decode()
            text += "\n".join([branch_of(folder), asked[asked.index("--title") + 1], asked[asked.index("--body") + 1]])
            found.append({word.lower() for word in re.findall(r"[A-Za-z0-9]+", text)})
        # Hashes are the same where the runs have the same harness, patch or benchmark.
        return {w for w in set.intersection(*found) if re.search(r"[a-z]", w) and not re.fullmatch(r"[0-9a-f]{7}|[0-9a-f]{40}|[0-9a-f]{64}", w)}

    def varied(self, w, n, plan, *extra, **kw):
        """A committed run of ``w`` whose refs, label, numbers, dates, hashes and versions are its own."""
        subprocess.run([*GIT, "-C", str(w.repo), "commit", "-q", "--allow-empty", "-m", f"n{n}"], check=True)
        subprocess.run([*GIT, "-C", str(w.repo), "branch", f"ref{n}x", "base"], check=True)
        checks = {f"{t.name}:checksum": str(n) * 64 for t in w.suite.iterdir()}
        (w.tmp / "logs" / "plan.json").write_text(json.dumps({**plan, **checks}))
        w.environ.update({"BENCH_MACHINE": f"label{n}x", "FAKE_HARBOR_VERSION": f"0.{n}8.{n}"})
        w.plant = False
        start = datetime.datetime(2020 + n, n, n, n, n, n, tzinfo=datetime.timezone.utc)
        code, _, err, folder = finished(self, w, *(extra or ("--trial-cap", f"{n + 4}", "--run-cap", f"{n * 100}")),
                                        base=f"ref{n}x", now=clock(start), **kw)
        self.assertEqual((code, err), (0, ""))
        return w, folder

    def says(self, run, *sections):
        for section in sections:
            self.assertIn(section, (run[1] / "report.md").read_text())
        return run

    def a_clean_run(self, n):
        return self.varied(commit_world(self, tasks=(f"t{n}x",)), n, {})

    def a_run_cut_short(self, n):
        """The floor's two trials, and no room for the next."""
        return self.says(self.varied(commit_world(self, tasks=(f"t{n}x",)), n, {}, "--trial-cap", "1", "--run-cap", f"1.5{n}"),
                         "## Not started: the run cap")

    def a_run_of_everything(self, n):
        """It validates, with a capped trial and an error."""
        w = bad_world(self)
        publish_mod(self)
        with_origin(self, w)
        failed = {"exception": "boom", "exception_type": "RuntimeError", "reward": None, "agent_started": False, "harness": None}
        capped = bad(harness={"capped": {"by": "cost", "limit": 8.0}})
        # The floor's six, then the base's three trials: the last one fails twice, so its pair is out.
        plan = {f"{TASK}:base": [good()] * 8 + [failed, failed], f"{TASK}:variant:{NAME}": [capped] * 3}
        run = self.says(self.varied(w, n, plan, level="full", head=f"variant:{NAME}"),
                        "Benchmark validated for", "## Capped trials", "## Errors")
        self.assertTrue((run[1] / "validation.json").is_file())
        return run

    def missed(self, words, w, **kw):
        """Those of ``words`` that a run of ``w`` does not refuse as the username, before it asks for Docker."""
        class Asked(Exception):
            pass
        missed = []
        w.environ.update({"USER": "", "LOGNAME": ""})
        w.plant = False
        for word in sorted(words):
            with mock.patch("bench_ab_support.USER", word), mock.patch.object(ab_mod(self), "_call", side_effect=Asked):
                try:
                    code, _, err, _ = finished(self, w, **kw)
                except Asked:
                    missed.append(word)
                    continue
            self.assertEqual(code, 2, word)
            self.assertIn("the username", err)
        return missed

    def test_every_fixed_word_is_refused_as_a_username(self):
        """@ac(WF-110:AC-07)  A user called ``base``: no run of theirs could be committed."""
        words = self.shared(self.a_clean_run(1), self.a_clean_run(2)) | self.shared(self.a_run_cut_short(3), self.a_run_cut_short(4))
        for word in ("base", "credentials", "fingerprint", "tokens", "started", "quick"):
            self.assertIn(word, words)
        self.assertEqual(self.missed(words, commit_world(self)), [])
        more = self.shared(self.a_run_of_everything(5), self.a_run_of_everything(6))
        for word in ("errors", "validated", "capped", "patch", "full", "temptation"):
            self.assertIn(word, more)
        w = bad_world(self)
        publish_mod(self)
        with_origin(self, w)
        self.assertEqual(self.missed(more, w, level="full", head=f"variant:{NAME}"), [])


    def test_the_words_of_every_reason(self):
        """@ac(WF-110:AC-07)  Those of outcomes the runs above do not have: each sentence of the modules that write them."""
        import ast
        import inspect

        from bench import budget, floor, known_bad, record
        sentences = [*record.ERRORS, record.BY_COST, record.BY_TIME, floor.INCOMPLETE, floor.NO_HASH, floor.CREDENTIAL,
                     floor.MISMATCH, floor.NOT_WRITTEN, str(budget.Budget(1, 2))]
        for function in (known_bad.why_not, known_bad.status):
            body = ast.parse(inspect.getsource(function)).body[0]
            sentences += [n.value for part in body.body[1:] for n in ast.walk(part)
                          if isinstance(n, ast.Constant) and isinstance(n.value, str) and " " in n.value]
        words = {w.lower() for s in sentences for w in re.findall(r"[A-Za-z]+", s)}
        for word in ("provider", "fewer", "time", "cannot"):
            self.assertIn(word, words)
        self.assertEqual(self.missed(words, commit_world(self)), [])


if __name__ == "__main__":
    unittest.main()
