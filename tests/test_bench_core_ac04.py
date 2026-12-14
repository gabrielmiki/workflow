"""WF-105 AC-04: the harness of a runtime-app trial has its runtime configured, so G1 runs."""

import json
import unittest

from bench_harness_support import h, scratch_install
from bench_tasks_support import PLAIN, RUNTIME, TASKS, altered, real_trial, smoke, task

PROBE = "python3 probe.py"
# Runs in the container once the reference is applied; each file ends with its command's exit code.
REPORT = """
cd /app
said() { out=$1; shift; rc=0; "$@" > "/logs/agent/$out" 2>&1 || rc=$?; echo "exit $rc" >> "/logs/agent/$out"; }
said config.txt python3 .harness/bin/h config
python3 .harness/bin/h config show > /logs/agent/config.json
probe=$(python3 -c 'import json; print(json.load(open("/logs/agent/config.json")).get("runtime", {}).get("probe", "false"))')
said probe.txt $probe /prices/lamp
"""


class WithoutDocker(unittest.TestCase):
    def config(self, name):
        repo = scratch_install(self, config=task(self, name) / "harness.toml")
        p = h(repo, "config")
        self.assertEqual(p.returncode, 0, p.stderr)
        return repo, p.stdout

    def test_the_runtime_task_is_configured_and_plain_feature_is_not(self):
        """@ac(WF-105:AC-04)"""
        self.assertIn("N/A (not configured)", self.config(PLAIN)[1])
        self.assertNotIn("[runtime]", self.config(RUNTIME)[1])

    def test_an_unattended_run_may_run_the_probe(self):
        """@ac(WF-105:AC-04)"""
        repo, _ = self.config(RUNTIME)
        settings = json.loads((repo / ".claude" / "settings.json").read_text())
        self.assertIn(f"Bash({PROBE}:*)", settings["permissions"]["allow"])

    def test_only_the_runtime_task_has_a_runtime(self):
        """@ac(WF-105:AC-04)"""
        having = [t.name for t in smoke.tasks(TASKS) if "\n[runtime]" in (t / "harness.toml").read_text()]
        self.assertEqual(having, [RUNTIME])


class RealTrial(unittest.TestCase):
    def test_h_config_and_the_probe_in_the_trial(self):
        """@ac(WF-105:AC-04)"""
        folder = altered(self, RUNTIME, lambda text: text + REPORT)
        t = real_trial(self, folder, smoke.HARNESS_AGENT,
                       kwargs={"ref": "HEAD", "mode": "no-model", "task_dir": str(folder)})
        self.assertEqual(t.reward, 1.0)
        said = {name: (t.trial_dir / "agent" / name).read_text() for name in ("config.txt", "config.json", "probe.txt")}
        self.assertEqual(said["config.txt"].splitlines(), ["config ok: bench-task", "exit 0"])
        runtime = json.loads(said["config.json"])["runtime"]
        self.assertEqual((runtime["required"], runtime["probe"]), (True, PROBE))
        lines = said["probe.txt"].splitlines()
        self.assertEqual(lines[-1], "exit 0", lines)
        self.assertIn(r"body: b'lamp 19.90 \xe2\x82\xac\n'", lines)


if __name__ == "__main__":
    unittest.main()
