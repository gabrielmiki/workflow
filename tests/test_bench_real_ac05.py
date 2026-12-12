"""WF-126 AC-05: a resume continues the cycle's session in the container (real model calls:
BENCH_MODEL_TRIALS=1, a credential; cents, claude-haiku-5-5)."""

import re
import secrets
import shlex
import sys
import unittest

from bench_real_support import ROOT, credential_args, docker_run, image, require_model, trial_mod, usage_mod

SESSIONS = ROOT / "template" / ".harness" / "bin"


def headless_argv(prompt):
    """The cycle's first session, as the harness under test builds it (sessions.py headless)."""
    sys.path.insert(0, str(SESSIONS))
    try:
        from core.ports import sessions
        return sessions.ClaudeCode().headless(prompt, permission_mode="acceptEdits", max_turns=250,
                                              settings_path="/app/.claude/settings.json")
    finally:
        sys.path.remove(str(SESSIONS))


def nonce():
    return "velk" + "".join(secrets.choice("bdfgkmnprstvz") for _ in range(4)) + str(secrets.randbelow(9000) + 1000)


class Resume(unittest.TestCase):
    def test_the_resume_command_answers_from_the_first_sessions_turn(self):
        """@ac(WF-126:AC-05)"""
        require_model(self)
        mod, usage = trial_mod(self), usage_mod(self)
        word = nonce()
        first = shlex.join(headless_argv(f"Remember the word {word}. Reply OK."))
        resume = mod.resume_command("Which word did I ask you to remember? Reply with the word only.")
        script = (f"set -e; cd /app; git init -q; mkdir -p .claude; echo '{{}}' > .claude/settings.json; "
                  f"{first} > /dev/null; echo ===RESUME===; {resume}; echo ===USAGE===; {mod.usage_command()}")
        p = docker_run(self, image(self), script,
                       extra=[*credential_args(), "-e", "ANTHROPIC_MODEL=claude-haiku-5-5"])
        self.assertEqual(p.returncode, 0, p.stderr[-2000:])
        reply = p.stdout.split("===RESUME===", 1)[1].split("===USAGE===", 1)[0]
        self.assertRegex(reply, re.compile(rf"\b{word}\b", re.I))
        texts, _ = usage.read_output(p.stdout.split("===USAGE===", 1)[1])
        haiku = usage.summarize(texts)["models"].get("claude-haiku-5-5", {})
        self.assertGreaterEqual(haiku.get("messages", 0), 2)


if __name__ == "__main__":
    unittest.main()
