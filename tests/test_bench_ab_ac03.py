"""WF-101 AC-03: a broken environment is refused before any trial.  @ac(WF-101:AC-03)"""

import unittest

from bench_ab_support import ab_mod, harbor_calls, run, world, argv


class Refused(unittest.TestCase):
    def refused(self, w, args, *names, absent=()):
        ab_mod(self)
        code, out, err = run(self, w, args)
        self.assertEqual(code, 2, f"stdout: {out}\nstderr: {err}")
        for name in names:
            self.assertIn(name, err)
        for value in absent:
            self.assertNotIn(value, err + out)
        self.assertEqual(harbor_calls(w), [], "a trial started")
        self.assertEqual(list(w.results.iterdir()), [], "a run folder was created")

    def test_docker_not_running(self):
        """@ac(WF-101:AC-03)"""
        w = world(self, docker_exit=1)
        self.refused(w, argv(w), "docker", "exit 1")

    def test_harbor_not_runnable(self):
        """@ac(WF-101:AC-03)"""
        w = world(self)
        args = argv(w)
        args[args.index("--harbor") + 1] = str(w.tmp / "missing-prog")
        self.refused(w, args, "harbor")

    def test_harbor_version_fails(self):
        """@ac(WF-101:AC-03)"""
        w = world(self)
        w.environ["FAKE_HARBOR_VERSION_EXIT"] = "3"
        self.refused(w, argv(w), "harbor", "exit 3")

    def test_subscription_without_its_token(self):
        """@ac(WF-101:AC-03)"""
        w = world(self)
        del w.environ["CLAUDE_CODE_OAUTH_TOKEN"]
        self.refused(w, argv(w, "base", "head", "quick", "--auth", "subscription"), "CLAUDE_CODE_OAUTH_TOKEN")

    def test_api_key_without_its_key(self):
        """@ac(WF-101:AC-03)"""
        w = world(self)
        del w.environ["ANTHROPIC_API_KEY"]
        self.refused(w, argv(w, "base", "head", "quick", "--auth", "api-key"), "ANTHROPIC_API_KEY")

    def test_a_short_auth_variable_is_named_not_shown(self):
        """@ac(WF-101:AC-03)"""
        w = world(self)
        w.environ["ANTHROPIC_AUTH_TOKEN"] = "Zq9#x"
        self.refused(w, argv(w, "base", "head", "quick", "--auth", "api-key"), "ANTHROPIC_AUTH_TOKEN",
                     absent=("Zq9#x",))

    def test_the_base_ref_missing(self):
        """@ac(WF-101:AC-03)"""
        w = world(self)
        self.refused(w, argv(w, "no-such-base"), "no-such-base")

    def test_the_head_ref_missing(self):
        """@ac(WF-101:AC-03)"""
        w = world(self)
        self.refused(w, argv(w, "base", "no-such-head"), "no-such-head")

    def test_a_ref_starting_with_a_dash(self):
        """@ac(WF-101:AC-03)"""
        w = world(self)
        args = argv(w)[2:] + ["--", "base", "-x"]  # after "--", so argparse takes it as a ref
        self.refused(w, args, "-x")

    def test_a_commit_without_an_installer(self):
        """@ac(WF-101:AC-03)"""
        w = world(self)
        self.refused(w, argv(w, "base", "noinstall"), "install.py")

    def test_an_installer_that_fails(self):
        """@ac(WF-101:AC-03)"""
        w = world(self)
        self.refused(w, argv(w, "badinstall", "head"), "install", "badinstall", "exit 1")

    def test_an_empty_suite(self):
        """@ac(WF-101:AC-03)"""
        w = world(self, tasks=())
        self.refused(w, argv(w), "suite")

    def test_an_unknown_level_or_auth_mode(self):
        """@ac(WF-101:AC-03)"""
        w = world(self)
        self.refused(w, argv(w, "base", "head", "huge"), "level")
        self.refused(w, argv(w, "base", "head", "quick", "--auth", "password"), "auth")


if __name__ == "__main__":
    unittest.main()
