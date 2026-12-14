"""WF-106 AC-02: a variant that cannot be used is refused, before any trial."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from bench_bad_support import (NAME, RULE, TASK, VARIANT, added, argv, bad_world, git, patch, rev, run, takes_variant,
                               write_patch)
from bench_ab_support import harbor_calls, run_dirs, tool_records
from bench_harness_support import trial_mod

OF_IT = f"variant {NAME}: "


class Refused(unittest.TestCase):
    def check(self, w, start, *also, base="base", head=VARIANT, level="full", early=False):
        code, out, err = run(self, w, argv(w, base, head, level))
        self.assertEqual(code, 2, err)
        err = "".join(line for line in err.splitlines(True) if "tar: " not in line)  # it warns when the clock went back
        self.assertEqual(len(err.splitlines()), 1, err)
        self.assertTrue(err.startswith(f"ab: refused: {start}"), err)
        for text in also:
            self.assertIn(text, err)
        self.assertEqual((harbor_calls(w), run_dirs(w)), ([], []))
        if early:
            self.assertEqual(tool_records(w, "docker"), [])

    def test_a_patch_that_does_not_apply_to_the_base(self):
        """@ac(WF-106:AC-02)"""
        self.check(bad_world(self), OF_IT, "does not apply", base="head")  # its harness has no rule.py

    def test_a_patch_that_leaves_the_harness_as_it_was(self):
        """@ac(WF-106:AC-02)"""
        w = bad_world(self)
        write_patch(w, added("template/notes.txt"))
        self.check(w, OF_IT, "template/.harness/bin")

    def test_a_patch_that_touches_anything_else_than_the_template(self):
        """@ac(WF-106:AC-02)"""
        others = {"changed": patch("ci", "co", "ci/README.md"), "added": added("extra.py"),
                  "removed": "diff --git a/ci/README.md b/ci/README.md\ndeleted file mode 100644\n"
                             "--- a/ci/README.md\n+++ /dev/null\n@@ -1 +0,0 @@\n-ci\n",
                  "made executable": "diff --git a/install.py b/install.py\nold mode 100644\nnew mode 100755\n"}
        for what, other in others.items():
            with self.subTest(what):
                w = bad_world(self)
                write_patch(w, patch() + other)
                self.check(w, OF_IT, "outside template/")

    def test_a_name_that_is_no_variant(self):
        """@ac(WF-106:AC-02)"""
        self.check(bad_world(self), "variant nope: ", NAME, head="variant:nope", early=True)
        for name in ("", "../x", "a/b", "-x"):
            with self.subTest(name):
                self.check(bad_world(self), f"variant {name!r}: ", head=f"variant:{name}", early=True)

    def test_a_variant_where_none_can_run(self):
        """@ac(WF-106:AC-02)"""
        self.check(bad_world(self), f"the base {VARIANT!r}", base=VARIANT, head="head", early=True)
        self.check(bad_world(self), OF_IT, "smoke", level="smoke", early=True)
        self.check(bad_world(self, tasks=("alpha",)), OF_IT, TASK, early=True)

    def test_the_unmodified_installer_fails_with_the_variant(self):
        """@ac(WF-106:AC-02)"""
        w = bad_world(self)
        (w.repo / "install.py").write_text("import pathlib, sys\nrule = pathlib.Path(__file__).parent / "
                                           f"{RULE!r}\nsys.exit('cannot install this' if 'False' in rule.read_text() else 0)\n")
        git(w, "commit", "-qam", "a picky installer")
        self.check(w, "install: ", NAME, "cannot install this")


class Nested(unittest.TestCase):
    def test_the_variant_is_applied_inside_another_repository(self):
        """@ac(WF-106:AC-02)"""
        mod = trial_mod(self)
        takes_variant(self, mod._export)
        w = bad_world(self)
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True)
            dest = Path(tmp) / "a" / "src"
            dest.mkdir(parents=True)
            mod._export(rev(w.repo, "base"), dest, w.repo, variant=NAME)
            self.assertEqual((dest / RULE).read_text(), "BLOCK = False\n")


if __name__ == "__main__":
    unittest.main()
