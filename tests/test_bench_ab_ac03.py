"""WF-101 AC-03: a broken environment is refused before any trial.  @ac(WF-101:AC-03)"""

import unittest
from pathlib import Path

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



class Isolated(unittest.TestCase):
    def test_the_scratch_install_runs_in_a_container_without_network(self):
        """@ac(WF-101:AC-03)  Review F-01: a ref's installer never runs on the host."""
        from bench_ab_support import tool_records
        ab_mod(self)
        w = world(self, tasks=("t1",))
        code, _, err = run(self, w, argv(w, level="smoke"))
        self.assertEqual(code, 0, err)
        docker = [r["argv"] for r in tool_records(w, "docker")]
        builds = [a for a in docker if a[:1] == ["build"]]
        runs = [a for a in docker if a[:1] == ["run"]]
        self.assertTrue(builds and all(a[-1] == str(w.suite / "t1" / "environment") for a in builds), builds)
        self.assertEqual(len(runs), 2, "one containerised install per ref")
        for a in runs:
            self.assertIn("--rm", a)
            self.assertEqual(a[a.index("--network") + 1], "none")
            self.assertIn("--user", a)
            mounts = [a[i + 1] for i, x in enumerate(a) if x == "-v"]
            self.assertTrue(any(m.endswith(":/src:ro") for m in mounts), mounts)
            self.assertFalse([x for x in a if any(v in x for v in ("TOKEN", "API_KEY"))])
            self.assertIn("install.py", " ".join(a))

    def test_a_malicious_installer_cannot_write_to_the_host(self):
        """@ac(WF-101:AC-03)  Review F-01, against real Docker (BENCH_TRIALS=1)."""
        import uuid
        from bench_ab_support import _git, make_repo, rev
        from bench_harness_support import trial_mod
        from bench_smoke_support import TASK, require_docker
        require_docker(self)
        mod = trial_mod(self)
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="wf101-evil-"))
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        repo = make_repo(tmp)
        target = Path("/tmp") / f"wf101-evil-{uuid.uuid4().hex}"
        self.addCleanup(lambda: target.unlink(missing_ok=True))
        _git(repo, "switch", "-qc", "evil")
        (repo / "install.py").write_text(f"open({str(target)!r}, 'w').write('pwned')\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "evil")
        mod.check_install(rev(repo, "evil"), root=repo, config=TASK / "harness.toml", ref="evil",
                          image_dir=TASK / "environment")
        self.assertFalse(target.exists(), "the installer wrote to the host")
        mod.check_install(mod.resolve("HEAD"), config=TASK / "harness.toml", ref="HEAD",
                          image_dir=TASK / "environment")


if __name__ == "__main__":
    unittest.main()
