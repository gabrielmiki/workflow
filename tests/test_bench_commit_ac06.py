"""WF-110 AC-06: the manifest names the machine by its label.  @ac(WF-110:AC-06)"""

import json
import subprocess
import unittest

from bench_ab_support import HOST, MODEL, model_calls, rev
from bench_bad_support import NAME, bad_world, sha
from bench_commit_support import branch_of, clock, commit_world, finished, publish_mod, tree, with_origin


class Manifest(unittest.TestCase):
    def ticks(self, w):
        """A clock that moves, and what it said after how many model trials."""
        tick, log = clock(), []

        def now():
            log.append((tick(), len(model_calls(w))))
            return log[-1][0]
        return now, log

    def check(self, w, folder, log, trials, **want):
        manifest = json.loads((folder / "manifest.json").read_text())
        ended = manifest.pop("ended")
        started = log[0][0]
        self.assertEqual(manifest, {"run": folder.name, "machine": "unlabelled", "harbor_version": "0.28.0",
                                    "started": started.strftime("%Y-%m-%dT%H:%M:%SZ"), **want})
        self.assertTrue(folder.name.startswith(started.strftime("%Y%m%dT%H%M%SZ")))
        after = {at.strftime("%Y-%m-%dT%H:%M:%SZ") for at, done in log if done == trials}
        self.assertIn(ended, after)
        self.assertNotEqual(ended, manifest["started"])
        return manifest

    def test_the_whole_manifest(self):
        """@ac(WF-110:AC-06)"""
        w = commit_world(self)
        w.environ["BENCH_MACHINE"] = "lab 1"
        w.environ["ANTHROPIC_API_KEY"] = "another-key-1234"
        now, log = self.ticks(w)
        code, _, err, folder = finished(self, w, "--trial-cap", "5", "--run-cap", "20.5", "--auth", "api-key", now=now)
        self.assertEqual((code, err), (0, ""))
        manifest = self.check(
            w, folder, log, 2, machine="lab 1", level="quick", model=MODEL, trial_cap=5, run_cap=20.5, auth="api-key",
            base={"ref": "base", "commit": rev(w.repo, "base")},
            head={"ref": "head", "commit": rev(w.repo, "head"), "variant": None, "patch": None},
            noise_floor="cached, computed 2026-01-02T03:04:05Z")
        self.assertNotIn(type(manifest["trial_cap"]), (str, bool))
        for name, data in tree(w.origin, branch_of(folder)).items():
            for word in HOST.split("."):
                self.assertNotIn(word.encode(), data.lower() if word != "lan" else b"", name)

    def test_of_a_variant_run(self):
        """@ac(WF-110:AC-06)"""
        publish_mod(self)
        w = with_origin(self, bad_world(self))
        now, log = self.ticks(w)
        code, _, err, folder = finished(self, w, level="full", head=f"variant:{NAME}", now=now)
        self.assertEqual(code, 0, err)
        self.check(w, folder, log, 12, level="full", model=MODEL, trial_cap=8, run_cap=200, auth="subscription",
                   base={"ref": "base", "commit": rev(w.repo, "base")},
                   head={"ref": f"variant:{NAME}", "commit": rev(w.repo, "base"), "variant": NAME, "patch": sha(w)},
                   noise_floor="computed in this run")

    def test_a_file_that_cannot_be_written(self):
        """@ac(WF-110:AC-06)  The trials are paid for: the report stays, and nothing is committed."""
        from unittest import mock

        mod = publish_mod(self)
        w = commit_world(self)
        with mock.patch.object(mod, "MANIFEST", "report.md/manifest.json"):
            code, out, err, folder = finished(self, w)
        self.assertEqual(code, 0, err)
        self.assertIn("report: ", out)
        self.assertTrue((folder / "report.md").is_file())
        self.assertIn("manifest.json", err)
        self.assertEqual(subprocess.run(["git", "-C", str(w.origin), "branch", "--list", "bench/*"], capture_output=True).stdout, b"")


if __name__ == "__main__":
    unittest.main()
