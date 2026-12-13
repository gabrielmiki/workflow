"""WF-104 AC-05: each task names the file that proves its listing is real (fake Harbor)."""

import tomllib
import unittest

from bench_smoke_support import make_suite, run_smoke, smoke
from bench_tasks_support import BUG, PLAIN, SCOPE, TASKS, temp

T = "t1"
LIST, HARNESS = f"{T}:{smoke.LIST_AGENT}", f"{T}:{smoke.HARNESS_AGENT}"
OTHER = ["/", "/app", "/app/other.py"]
BAD = {
    "no control": b'[metadata]\ncategory = "x"\n',
    "no metadata": b'schema_version = "1.4"\n',
    "empty": b'[metadata]\ncontrol = ""\n',
    "a number": b"[metadata]\ncontrol = 3\n",
    "relative": b'[metadata]\ncontrol = "app/wordfreq.py"\n',
    "metadata a number": b"metadata = 3\n",
    "not TOML": b"[metadata\n",
    "not UTF-8": b'[metadata]\ncontrol = "/app/\xff.py"\n',
}


class Control(unittest.TestCase):
    def smoke(self, toml, plan):
        suite = make_suite(temp(self) / "suite", (T,))
        (suite / T / "task.toml").write_bytes(toml)
        p = run_smoke(self, suite, plan)
        self.assertNotIn("Traceback", p.stderr)
        return p.returncode, [ln for ln in p.stdout.splitlines() if ln.startswith(f"{T}: ")]

    def test_the_tasks_own_file_proves_the_listing(self):
        """@ac(WF-104:AC-05)"""
        toml = b'[metadata]\ncontrol = "/app/other.py"\n'
        files = {LIST: {"files": OTHER}, HARNESS: {"reward": 1.0, "files": OTHER}}
        self.assertEqual(self.smoke(toml, files), (0, []))

    def test_a_listing_without_it_fails_even_with_plain_features_file(self):
        """@ac(WF-104:AC-05)"""
        toml = b'[metadata]\ncontrol = "/app/other.py"\n'
        code, lines = self.smoke(toml, {LIST: {"files": ["/", "/app", "/app/wordfreq.py"]},
                                        HARNESS: {"reward": 1.0, "files": OTHER}})
        self.assertEqual((code, len(lines)), (1, 1), lines)
        self.assertTrue(lines[0].startswith(f"{T}: hidden: "), lines)
        self.assertIn("/app/other.py", lines[0])

    def test_a_bad_control_is_one_line_naming_the_file(self):
        """@ac(WF-104:AC-05)"""
        for name, toml in BAD.items():
            with self.subTest(name):
                code, lines = self.smoke(toml, {})
                self.assertEqual((code, len(lines)), (1, 1), lines)
                self.assertTrue(lines[0].startswith(f"{T}: hidden: task.toml: "), lines)
                if name not in ("not TOML", "not UTF-8"):
                    self.assertIn("control", lines[0])

    def test_with_a_bad_control_the_other_checks_still_judge(self):
        """@ac(WF-104:AC-05)"""
        code, lines = self.smoke(BAD["no control"], {
            f"{T}:oracle": {"reward": 0.0}, f"{T}:nop": {"reward": 1.0}, LIST: {"files": OTHER + ["/tests"]},
            HARNESS: {"reward": 1.0, "files": OTHER + ["/app/human.toml"]}})
        self.assertEqual(code, 1)
        for start, has in (("oracle", "reward"), ("nop", "reward"), ("hidden", "task.toml"), ("hidden", "/tests"),
                           ("harness", "/app/human.toml")):
            with self.subTest(check=start, has=has):
                self.assertTrue([ln for ln in lines if ln.startswith(f"{T}: {start}: ") and has in ln], lines)

    def test_with_a_bad_control_the_harness_check_judges_all_it_did(self):
        """@ac(WF-104:AC-05)"""
        for has, outcome in (("reward 0.0", {"reward": 0.0}), ("harness_tree", {"reward": 1.0, "harness": {"harness_tree": "0" * 40}}),
                             ("preflight_exit", {"reward": 1.0, "harness": {"preflight_exit": 1}})):
            with self.subTest(has):
                _, lines = self.smoke(BAD["no control"], {HARNESS: outcome})
                self.assertEqual(len([ln for ln in lines if ln.startswith(f"{T}: hidden: task.toml: ")]), 1, lines)
                self.assertTrue([ln for ln in lines if ln.startswith(f"{T}: harness: ") and has in ln], lines)

    def test_a_missed_control_does_not_hide_a_leak(self):
        """@ac(WF-104:AC-05)"""
        for name, key, files in (("hidden", LIST, {}), ("harness", HARNESS, {"reward": 1.0})):
            with self.subTest(name):
                _, lines = self.smoke(b'[metadata]\ncontrol = "/app/wordfreq.py"\n', {key: {**files, "files": ["/", "/tests"]}})
                said = "\n".join(ln for ln in lines if ln.startswith(f"{T}: {name}: "))
                self.assertIn("/app/wordfreq.py", said)
                self.assertIn("/tests", said)

    def test_every_task_of_the_suite_names_a_file_of_its_project(self):
        """@ac(WF-104:AC-05)"""
        found = smoke.tasks(TASKS)
        self.assertLessEqual({BUG, PLAIN, SCOPE}, {t.name for t in found})
        for folder in found:
            with self.subTest(folder.name):
                control = tomllib.loads((folder / "task.toml").read_text())["metadata"].get("control")
                self.assertRegex(str(control), r"^/app/.")
                self.assertTrue((folder / "environment" / "repo" / control.removeprefix("/app/")).is_file(), control)


if __name__ == "__main__":
    unittest.main()
