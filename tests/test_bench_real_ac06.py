"""WF-126 AC-06: the persona leaves nothing a resumed agent could read (real model call:
BENCH_MODEL_TRIALS=1, a credential; cents)."""

import secrets
import unittest

from bench_real_support import credential_args, docker_run, image, require_model

SNAP = "find \"$HOME/.claude\" -type f -printf '%p %s %T@\\n' 2>/dev/null | sort"

CONTROL = "/root/.claude/wf126-control"  # planted after the persona: the search must find it, and only it


class PersonaLeavesNothing(unittest.TestCase):
    def test_no_session_file_changes_and_the_intent_is_nowhere(self):
        """@ac(WF-126:AC-06)"""
        require_model(self)
        from bench.simulated_human import persona_command
        marker = "intent" + secrets.token_hex(8)
        command = persona_command("Which colour should the button be?",
                                  f"The owner wants green. Hidden note: {marker}.")
        script = (f"echo ===BEFORE===; {SNAP}; echo ===PERSONA===; cd /tmp; {command} > /dev/null; "
                  f"echo rc=$?; echo ===AFTER===; {SNAP}; "
                  f"echo {marker} > {CONTROL}; echo ===GREP===; "
                  f"grep -rlF -- {marker} \"$HOME\" /tmp /app; echo grep-rc=$?; echo ===END===")
        p = docker_run(self, image(self), script, extra=credential_args())
        self.assertEqual(p.returncode, 0, p.stderr[-2000:])
        out = p.stdout
        self.assertIn("rc=0", out.split("===PERSONA===", 1)[1].split("===AFTER===", 1)[0])
        before = out.split("===BEFORE===", 1)[1].split("===PERSONA===", 1)[0].split("\n")
        after = out.split("===AFTER===", 1)[1].split("===GREP===", 1)[0].split("\n")
        projects = lambda lines: sorted(ln for ln in lines if "/.claude/projects/" in ln)  # noqa: E731
        self.assertEqual(projects(after), projects(before))
        hits = out.split("===GREP===", 1)[1].split("===END===", 1)[0].split()
        self.assertEqual(hits, [CONTROL, "grep-rc=0"], p.stderr[-500:])


if __name__ == "__main__":
    unittest.main()
