"""WF-163 AC-07: --variant-from stamps the workflow checkout."""

import unittest

from run_capture_support import SKILL, Case, assistant, command, said


class Variant(Case):
    def setUp(self):
        super().setUp()
        self.t = self.transcript([command(SKILL), said("an answer"), assistant({"input_tokens": 1, "output_tokens": 1})])

    def test_the_flag_adds_the_branch_and_the_head_of_the_checkout(self):
        """@ac(WF-163:AC-07)"""
        checkout = self.tmp / "wf"
        checkout.mkdir()
        (checkout / "f.txt").write_text("x\n")
        head = self.init_repo(checkout, branch="exp-x")
        meta = self.meta(self.capture_ok(self.t, "--variant-from", str(checkout)))
        self.assertEqual(meta["variant_branch"], "exp-x")
        self.assertEqual(meta["variant_commit"], head)

    def test_without_the_flag_both_keys_are_present_and_null(self):
        """@ac(WF-163:AC-07)"""
        meta = self.meta(self.capture_ok(self.t))
        for key in ("variant_branch", "variant_commit"):
            self.assertIn(key, meta)
            self.assertIsNone(meta[key])


if __name__ == "__main__":
    unittest.main()
