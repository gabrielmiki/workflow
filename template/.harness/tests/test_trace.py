import contextlib
import io
import json

from support import GitRepoCase

from core.records import state
from commands.gates import actrace as trace

PASS = "raise SystemExit(0)\n"
FAIL = "raise SystemExit(1)\n"


class TraceCase(GitRepoCase):
    def setUp(self):
        super().setUp()
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01", "AC-02"])

    def add_test(self, name, tags, body=PASS, where="src/app/tests"):
        header = "".join(f"# @ac({t})\n" for t in tags)
        return self.write(f"{where}/{name}", header + body)

    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = trace.main(self.cfg, list(argv))
        return code, json.loads(out.getvalue())


class Green(TraceCase):
    def test_all_acs_tagged_and_passing_is_ok(self):
        self.add_test("test_a.py", ["T-1:AC-01"])
        self.add_test("test_b.py", ["T-1:AC-02"])
        code, result = self.run_cli("T-1")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["untested"], [])
        self.assertEqual(result["ac_map"]["AC-01"][0], {"file": "src/app/tests/test_a.py", "line": 1})
        self.assertTrue(state.read(self.cfg, "T-1")["gates"]["G0"]["ok"])

    def test_untested_ac_fails(self):
        self.add_test("test_a.py", ["T-1:AC-01"])
        code, result = self.run_cli("T-1")
        self.assertEqual(code, 1)
        self.assertEqual(result["untested"], ["AC-02"])

    def test_undeclared_ac_fails(self):
        self.add_test("test_a.py", ["T-1:AC-01", "T-1:AC-02", "T-1:AC-03"])
        code, result = self.run_cli("T-1")
        self.assertEqual(code, 1)
        self.assertEqual(result["undeclared"], ["AC-03"])

    def test_red_run_fails(self):
        self.add_test("test_a.py", ["T-1:AC-01", "T-1:AC-02"], FAIL)
        self.assertEqual(self.run_cli("T-1")[0], 1)

    def test_no_tests_collected_is_red(self):
        self.write("tools/runner.py", "import sys\nsys.exit(5)\n")
        self.add_test("test_a.py", ["T-1:AC-01", "T-1:AC-02"])
        code, result = self.run_cli("T-1")
        self.assertEqual(code, 1)
        self.assertTrue(result["no_tests"])

    def test_no_tests_output_is_red_even_on_exit_0(self):
        self.write("tools/runner.py", "print('collected 0 items')\n")
        self.add_test("test_a.py", ["T-1:AC-01", "T-1:AC-02"])
        code, result = self.run_cli("T-1")
        self.assertEqual(code, 1)
        self.assertEqual(result["run_exit"], 0)
        self.assertTrue(result["no_tests"])

    def test_other_tickets_tags_are_ignored_and_never_cover(self):
        self.add_test("test_a.py", ["T-1:AC-01", "T-2:AC-02", "T-2:AC-09"])
        code, result = self.run_cli("T-1")
        self.assertEqual(result["untested"], ["AC-02"])
        self.assertEqual(result["undeclared"], [])

    def test_bare_tag_is_a_warning_credited_to_nobody(self):
        self.add_test("test_a.py", ["T-1:AC-01", "AC-02"])
        code, result = self.run_cli("T-1")
        self.assertEqual(result["untested"], ["AC-02"])
        self.assertEqual(result["unnamespaced"][0]["ac"], "AC-02")

    def test_out_of_scope_and_non_test_files_are_not_scanned(self):
        self.add_test("test_a.py", ["T-1:AC-01", "T-1:AC-02"], where="src/other/tests")
        self.write("src/app/helpers.py", "# @ac(T-1:AC-01)\n")
        self.assertEqual(self.run_cli("T-1")[1]["untested"], ["AC-01", "AC-02"])

    def test_amended_scope_is_scanned(self):
        self.add_test("test_a.py", ["T-1:AC-01", "T-1:AC-02"], where="src/other/tests")
        state.amend(self.cfg, "T-1", "src/other/tests/*.py", "AC-01 lives next to the shared fixtures it needs")
        self.assertEqual(self.run_cli("T-1")[0], 0)

    def test_single_ac_mode(self):
        self.add_test("test_a.py", ["T-1:AC-01"])
        code, result = self.run_cli("T-1", "--ac", "AC-01")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["gate"], "G0:AC-01")


class Red(TraceCase):
    def test_expect_red_passes_on_tagged_failing_tests(self):
        self.add_test("test_a.py", ["T-1:AC-01", "T-1:AC-02"], FAIL)
        code, result = self.run_cli("T-1", "--expect", "red")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["gate"], "RED")

    def test_expect_red_fails_when_green_untested_or_nothing_collected(self):
        self.add_test("test_a.py", ["T-1:AC-01", "T-1:AC-02"])
        self.assertEqual(self.run_cli("T-1", "--expect", "red")[0], 1)
        self.write("src/app/tests/test_a.py", "# @ac(T-1:AC-01)\n" + FAIL)
        self.assertEqual(self.run_cli("T-1", "--expect", "red")[0], 1)
        self.write("tools/runner.py", "import sys\nsys.exit(5)\n")
        self.write("src/app/tests/test_a.py", "# @ac(T-1:AC-01)\n# @ac(T-1:AC-02)\n" + FAIL)
        self.assertEqual(self.run_cli("T-1", "--expect", "red")[0], 1)


class VerifyOnly(GitRepoCase):
    def test_verify_only_runs_the_area_verify_commands(self):
        state.init(self.cfg, "T-5", "ops", ["ops/x/**"], ["AC-01"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = trace.main(self.cfg, ["T-5"])
        result = json.loads(out.getvalue())
        self.assertEqual(code, 0, result)
        self.assertEqual(result["mode"], "verify-only")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(trace.main(self.cfg, ["T-5", "--expect", "red"]), 2)


class BadConfig(TraceCase):
    config_text = GitRepoCase.config_text.replace("{ticket}:", "")

    def test_tag_without_ticket_placeholder_is_an_error(self):
        code, result = self.run_cli("T-1")
        self.assertEqual(code, 2)
        self.assertIn("{ticket}", result["error"])
