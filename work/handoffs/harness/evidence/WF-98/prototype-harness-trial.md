# WF-98 prototype: one real Harbor 0.28.0 trial of plain-feature with a throwaway harness agent (ref v1.0, no-model mode)
Date 2026-12-11. Image: python:3.12-slim + git (apt). Wall clock 33 s. Paths are relative to the session's scratch folder.

## result.json
verifier_result: {'rewards': {'reward': 1.0}}
exception_info: None

## host: git rev-parse v1.0:template/.harness/bin
3d2d88fddeba174e9f9a7527952bdaa57ef73d4e

## agent log (container commands)
$ cd /app && git init -q -b main && git -c user.name=bench -c user.email=bench@localhost add -A && git -c user.name=bench -c user.email=bench@localhost commit -qm start
-> 0
$ cd /app && python3 /opt/harness-src/install.py /app --ci none --config /opt/bench/harness.toml > /dev/null && python3 .harness/bin/h render > /dev/null
-> 0
$ cd /app && git -c user.name=bench -c user.email=bench@localhost add -A && git -c user.name=bench -c user.email=bench@localhost commit -qm 'install harness' && git rev-parse HEAD:.harness/bin
-> 0
3d2d88fddeba174e9f9a7527952bdaa57ef73d4e

$ cd /app && python3 .harness/bin/h ticket validate work/tickets/BENCH-1.md && git -c user.name=bench -c user.email=bench@localhost add -A && git -c user.name=bench -c user.email=bench@localhost commit -qm ticket
-> 0
ok   work/tickets/BENCH-1.md
1/1 valid

$ cd /app && python3 .harness/bin/h cycle --preflight-only
-> 0
==> Preflight
  warn [runtime] is not configured, so G1 is recorded as 'N/A (not configured)'. If this project has a runnable app, configure it: G1 is what catches test escapes
  warn G0b will select no test directory for area app: it has no test_dirs and [gates] area_always is empty, so G0b passes having run nothing
  ok   worktree clean (evidence files and the signal store exempt)
  ok   no active ticket (a fresh run arms one)
PREFLIGHT OK

$ cd /app && bash /solution/solve.sh
-> 0

## the throwaway task config (harness.toml)
[project]
name           = "bench-task"
ticket_pattern = 'BENCH-\d+'
default_branch = "main"
language       = "en"

[tracker]
kind = "local"
dir  = "work/tickets"

[areas.app]
paths = ["*.py", "README.md"]
loop  = "tdd"

[paths]
foundation   = ["AGENTS.md", "CLAUDE.md", "docs/adr/**"]
always_allow = ["work/handoffs/**", "work/retros/**", "work/tickets/**", "work/drafts/**"]
test_globs   = ["test_*.py"]

[ac]
tag = '@ac\({ticket}:(AC-\d{{2}})\)'
run = "python3 -m unittest {files}"
no_tests_exit_codes = [5]

[gates]
light = []
area  = "python3 -m unittest discover -s ."
full  = ["python3 -m unittest discover -s ."]

[review]
mode    = "single"
forge   = "none"
command = "python3 /opt/bench/fake_reviewer.py {output} {worktree}"
model   = "fake"

## the throwaway fake reviewer
"""Fake cross-family reviewer: zero findings for the head it is given."""
import json, subprocess, sys
out, worktree = sys.argv[1], sys.argv[2]
sys.stdin.read()
head = subprocess.run(["git", "-C", worktree, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
json.dump({"schema_version": "1", "reviewed_sha": head, "review_complete": True, "incomplete_reason": "",
           "summary": "benchmark fake reviewer: no findings", "findings": []}, open(out, "w"))
