"""WF-126 AC-01: the task image carries Claude Code, pinned (real Docker: BENCH_TRIALS=1)."""

import json
import re
import subprocess
import unittest

from bench_real_support import TASK, image, require_docker

DOCKERFILE = TASK / "environment" / "Dockerfile"


def pinned_version(case):
    m = re.search(r"^ARG CLAUDE_CODE_VERSION=(\S+)\s*$", DOCKERFILE.read_text(), re.M)
    case.assertIsNotNone(m, "the Dockerfile pins no ARG CLAUDE_CODE_VERSION")
    return m.group(1)


class PinnedCli(unittest.TestCase):
    def test_the_pin_is_an_exact_version(self):
        """@ac(WF-126:AC-01)"""
        self.assertRegex(pinned_version(self), r"^\d+\.\d+\.\d+$")

    def test_the_image_runs_the_pinned_cli_offline_with_updates_and_traffic_off(self):
        """@ac(WF-126:AC-01)"""
        require_docker(self)
        version = pinned_version(self)
        img = image(self)
        p = subprocess.run(["docker", "run", "--rm", "--network", "none", img, "claude", "--version"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), f"{version} (Claude Code)")
        inspect = subprocess.run(["docker", "image", "inspect", img], capture_output=True, text=True, timeout=60)
        env = json.loads(inspect.stdout)[0]["Config"]["Env"]
        self.assertIn("DISABLE_AUTOUPDATER=1", env)
        self.assertIn("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1", env)


if __name__ == "__main__":
    unittest.main()
