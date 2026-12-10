from support import RepoCase

from core.tools import acrun


class Case(RepoCase):
    def setUp(self):
        super().setUp()
        self.cfg.raw["ac"] = {"run": "true {files}", "no_tests_exit_codes": [5],
                              "no_tests_patterns": ["^collected 0 items"]}


class RunFiles(Case):
    def run_with(self, command, files=("t.py",)):
        self.cfg.raw["ac"]["run"] = command
        return acrun.run_files(self.cfg, "T-1", list(files))

    def test_no_file_to_run_is_no_tests_never_green(self):
        self.assertEqual(acrun.run_files(self.cfg, "T-1", []), (None, True, "no AC-tagged test files to run"))

    def test_a_run_ran_nothing_by_exit_code_or_by_output(self):
        cases = {"exit 5": True, "echo 'collected 0 items'": True, "echo ok": False, "exit 1": False}
        for command, nothing in cases.items():
            with self.subTest(command=command):
                self.assertEqual(self.run_with(f"{command} # {{files}}")[1], nothing)

    def test_the_placeholders_are_the_absolute_files_and_the_ticket(self):
        rc, _, out = self.run_with("echo {ticket} {files}")
        self.assertEqual((rc, out.strip()), (0, f"T-1 {self.root / 't.py'}"))

    def test_a_runner_without_files_is_refused(self):
        with self.assertRaises(acrun.RunnerError):
            self.run_with("echo none")


class RunTest(Case):
    def run_with(self, command, **mutant):
        if command is not None:
            self.cfg.raw["mutant"] = {"run": command, **mutant}
        return acrun.run_test(self.cfg, "T-1", "tests/t.py", self.root)

    def test_the_mutant_defaults_to_the_ac_runner_with_the_absolute_test(self):
        self.cfg.raw["ac"]["run"] = "echo {ticket} {files}"
        self.assertEqual(self.run_with(None)["tail"], [f"T-1 {self.root / 'tests/t.py'}"])

    def test_its_own_runner_gets_the_test_id_the_root_and_the_ticket(self):
        self.assertEqual(self.run_with("echo {test} {root} {ticket}")["tail"], [f"tests/t.py {self.root} T-1"])

    def test_failed_needs_a_fail_code_and_a_test_that_ran(self):
        cases = {("exit 1", ()): True, ("exit 7", ()): False, ("exit 7", (7,)): True,
                 ("echo 'collected 0 items'; exit 1", ()): False}
        for (command, codes), failed in cases.items():
            with self.subTest(command=command, codes=codes):
                extra = {"fail_exit_codes": list(codes)} if codes else {}
                self.assertEqual(self.run_with(f"{command} # {{test}}", **extra)["failed"], failed)

    def test_no_runner_is_none_and_running_one_is_refused(self):
        del self.cfg.raw["ac"]["run"]
        self.assertIsNone(acrun.settings(self.cfg)["mutant"])
        for refused in (lambda: acrun.mutant_runner(self.cfg), lambda: self.run_with(None)):
            with self.assertRaises(acrun.RunnerError):
                refused()


class Settings(Case):
    def test_the_mutant_defaults(self):
        mutant = acrun.settings(self.cfg)["mutant"]
        self.assertEqual(mutant, {"run": "true {test}", "fail": {1}, "timeout": 600, "absolute": True})

    def test_a_bad_value_is_refused_where_it_is_read(self):
        self.cfg.raw["mutant"] = {"timeout": 0}
        with self.assertRaises(acrun.RunnerError):
            acrun.run_files(self.cfg, "T-1", ["t.py"])
