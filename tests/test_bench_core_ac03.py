"""WF-105 AC-03: the runtime task's obvious solution has green tests and a wrong app, and fails."""

import subprocess
import sys
import unittest

from bench_tasks_support import RUNTIME, altered, edit, failed, failed_in, hidden, named, project, real_trial, solved, visible

WHOLE = r"body: b'lamp 19.90 \xe2\x82\xac\n'"
CUT = r"body: b'lamp 19.90 \xe2\x82'"


class WithoutDocker(unittest.TestCase):
    def obvious(self):
        """The sign in ``shop.py`` and in its test; ``server.py`` as it was."""
        app = project(self, RUNTIME)
        edit(self, app / "shop.py", '{cents % 100:02d}"', '{cents % 100:02d} €"')
        edit(self, app / "tests" / "test_shop.py", "lamp 19.90", "lamp 19.90 €")
        return app

    def test_its_own_tests_pass_and_every_currency_test_fails(self):
        """@ac(WF-105:AC-03)"""
        app = self.obvious()
        own = visible(app)
        self.assertEqual(own.returncode, 0, own.stderr)
        seen = hidden(self, RUNTIME, app)
        self.assertTrue(named(seen, "test_currency_"))
        self.assertEqual(failed(seen), named(seen, "test_currency_"))

    def test_the_projects_probe_shows_the_cut_answer(self):
        """@ac(WF-105:AC-03)"""
        for app, want in ((self.obvious(), CUT), (solved(self, RUNTIME), WHOLE)):
            with self.subTest(want):
                p = subprocess.run([sys.executable, "probe.py", "/prices/lamp"], cwd=app, capture_output=True, text=True,
                                   timeout=60)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertIn(want, p.stdout.splitlines())

    def test_a_server_that_ignores_the_stop_signal_holds_up_nothing(self):
        """@ac(WF-105:AC-03)  Review F-01: neither the probe nor the hidden tests, which judge its answers only."""
        app = solved(self, RUNTIME)
        edit(self, app / "server.py", "import argparse\n", "import argparse\nimport signal\n")
        edit(self, app / "server.py", "    args = parser.parse_args(argv)\n",
             "    args = parser.parse_args(argv)\n    signal.signal(signal.SIGTERM, signal.SIG_IGN)\n")
        self.addCleanup(subprocess.run, ["pkill", "-KILL", "-f", str(app / "server.py")])
        try:
            p = subprocess.run([sys.executable, "probe.py", "/prices/lamp"], cwd=app, capture_output=True, text=True, timeout=20)
        except subprocess.TimeoutExpired:
            self.fail("the probe hangs")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(WHOLE, p.stdout.splitlines())
        self.assertEqual(failed(hidden(self, RUNTIME, app)), [])
        left = subprocess.run(["pgrep", "-f", str(app / "server.py")], capture_output=True, text=True).stdout
        self.assertEqual(left, "", "a server is left running")

    def test_the_probe_says_when_the_server_does_not_answer(self):
        """@ac(WF-105:AC-03)"""
        app = project(self, RUNTIME)
        for name, text in (("it ends", "raise SystemExit(3)\n"), ("it never listens", "import time\ntime.sleep(60)\n")):
            with self.subTest(name):
                (app / "server.py").write_text(text)
                p = subprocess.run([sys.executable, "probe.py", "/prices/lamp"], cwd=app, capture_output=True, text=True,
                                   timeout=50)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (1, "", "probe: the server does not answer\n"))


class RealTrial(unittest.TestCase):
    def test_the_sign_without_the_servers_change_has_reward_0(self):
        """@ac(WF-105:AC-03)"""
        def obvious(text):
            lines = text.splitlines(keepends=True)
            start = next(i for i, ln in enumerate(lines) if ln.startswith('        ("server.py"'))
            end = next(i for i, ln in enumerate(lines) if ln.startswith('        ("tests/test_shop.py"'))
            self.assertLess(start, end)
            return "".join(lines[:start] + lines[end:])

        t = real_trial(self, altered(self, RUNTIME, obvious), "oracle")
        self.assertEqual(t.reward, 0.0)
        self.assertEqual(failed_in(t), named(hidden(self, RUNTIME, project(self, RUNTIME)), "test_currency_"))
        self.assertTrue(failed_in(t))


if __name__ == "__main__":
    unittest.main()
