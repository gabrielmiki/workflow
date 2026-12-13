"""WF-104 AC-07: a task can say its ticket's type; the bug-fix task's ticket is a bug."""

import hashlib
import shutil
import tomllib
import unittest

from bench_harness_support import RecordingEnv, h, run_steps, scratch_install, trial_mod
from bench_tasks_support import BUG, PLAIN, SCOPE, TASKS, task, temp

PLAIN_TICKET = "7f003aa20517295177b1e21478cd2c0e206abca7679774ecc88a1dfa534b6e54"
MODES = (("no-model", None), ("model", "claude-sonnet-5-5"))
BAD = {"another type": b'[metadata]\nticket_type = "epic"\n', "a number": b"[metadata]\nticket_type = 3\n",
       "empty": b'[metadata]\nticket_type = ""\n', "a list": b'[metadata]\nticket_type = ["bug"]\n',
       "metadata a number": b"metadata = 3\n", "not TOML": b"[metadata\n", "not UTF-8": b'a = "\xff"\n', "missing": None}


class TicketType(unittest.TestCase):
    def ticket(self, folder, mode="no-model", model=None):
        env = RecordingEnv()
        _, err = run_steps(self, env, instruction=(folder / "instruction.md").read_text(), mode=mode, model=model,
                           task_dir=folder)
        self.assertIsNone(err)
        (text,) = [c[2].decode() for c in env.uploads() if c[1].endswith("/BENCH-1.md")]
        return text

    def kind(self, text):
        return tomllib.loads(text.split("+++\n")[1])["type"]

    def altered(self, toml):
        folder = temp(self) / PLAIN
        shutil.copytree(TASKS / PLAIN, folder)
        (folder / "task.toml").unlink()
        if toml is not None:
            (folder / "task.toml").write_bytes(toml)
        return folder

    def test_the_bug_fix_ticket_is_a_bug_in_both_modes_and_valid(self):
        """@ac(WF-104:AC-07)"""
        folder = task(self, BUG)
        texts = {self.ticket(folder, mode, model) for mode, model in MODES}
        self.assertEqual(len(texts), 1)
        (text,) = texts
        self.assertEqual(self.kind(text), "bug")
        repo = scratch_install(self)
        (repo / "work" / "tickets").mkdir(parents=True, exist_ok=True)
        (repo / "work" / "tickets" / "BENCH-1.md").write_text(text)
        p = h(repo, "ticket", "validate", "work/tickets/BENCH-1.md")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_a_named_type_is_the_tickets(self):
        """@ac(WF-104:AC-07)"""
        for kind in ("story", "task", "bug"):
            with self.subTest(kind):
                folder = self.altered(f'[metadata]\nticket_type = "{kind}"\n'.encode())
                self.assertEqual(self.kind(self.ticket(folder)), kind)

    def test_a_task_that_names_none_keeps_its_story(self):
        """@ac(WF-104:AC-07)"""
        for name in (PLAIN, SCOPE):
            for mode, model in MODES:
                with self.subTest(name, mode=mode):
                    folder = task(self, name)
                    text = self.ticket(folder, mode, model)
                    self.assertEqual(self.kind(text), "story")
                    self.assertEqual(text, trial_mod(self).ticket_text((folder / "instruction.md").read_text()))
        # the whole ticket as it was before a task could name a type (main at 2b42247)
        self.assertEqual(hashlib.sha256(self.ticket(TASKS / PLAIN).encode()).hexdigest(), PLAIN_TICKET)

    def test_a_task_without_a_metadata_table_keeps_its_story(self):
        """@ac(WF-104:AC-07)"""
        self.assertEqual(self.kind(self.ticket(self.altered(b'schema_version = "1.4"\n'))), "story")

    def test_a_bad_type_fails_before_anything_runs(self):
        """@ac(WF-104:AC-07)"""
        for name, toml in BAD.items():
            for mode, model in MODES:
                with self.subTest(name, mode=mode):
                    env = RecordingEnv()
                    _, err = run_steps(self, env, mode=mode, model=model, task_dir=self.altered(toml))
                    self.assertIsInstance(err, trial_mod(self).StepError)
                    self.assertIn("task.toml", str(err))
                    self.assertEqual(env.calls, [])


if __name__ == "__main__":
    unittest.main()
