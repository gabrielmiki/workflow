"""WF-177 repro: preflight with a codex 0.165.0 on PATH and [review] running codex."""
import os
import unittest

from support import GitRepoCase

from commands.many import configcmd
from commands.run import preflight
from core.records import config


class Repro(GitRepoCase):
    def test_old_codex(self):
        bindir = self.root.parent / f"{self.root.name}-bin"
        bindir.mkdir()
        fake = bindir / "codex"
        fake.write_text('#!/bin/sh\necho "codex-cli 0.165.0"\n')
        fake.chmod(0o755)
        self.write(".harness/config.toml", self.config_text + '\n[review]\ncommand = "codex exec -s read-only -"\n')
        self.commit_all()
        os.environ["PATH"] = f"{bindir}:{os.environ['PATH']}"
        cfg = config.load(self.root)
        ok, lines = preflight.run(cfg, configcmd.section_errors(cfg))
        print("\nok =", ok)
        print("\n".join(lines))
        self.assertFalse(ok, "preflight passed with codex 0.165.0")


if __name__ == "__main__":
    unittest.main()
