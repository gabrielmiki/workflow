"""``h quiet``: run a noisy command, keep its full log on disk, print only what a decision needs.

    h quiet --name <label> -- <command> [args…]

Test runners, type checkers and full gates print hundreds of lines per run, many times per
ticket, and every line stays in the session's context until a compaction. This prints the exit
code and the log path, the lines that name a cause on failure (capped), and the last few lines
(where every common tool prints its summary). The full log is under ``.harness/run/logs/``.
While the command runs, a marker under ``.harness/run/running/`` says so (the fleet watcher
reads it: a worker inside a long gate is not silent), and a run of 10 minutes or more under an
armed ticket leaves a ``gate_run`` signal, so a scorecard can tell a gate from a silence.

The command's exit code is returned **unchanged**, so this is safe where ``| tail`` is not: a
pipe reports the exit code of ``tail`` and hides a red run. The command runs as an argv list
from the current directory, with no shell; for a compound command pass
``bash -c '<cmd> && <cmd>'``. ``[quiet] cause_patterns`` adds project regexes to the defaults.
"""

from __future__ import annotations

import argparse
import sys

from commands.gates import gate
from core.tools import proc
from core.records import runs


def run(cfg, label: str, command: list[str]) -> int:
    with runs.running(cfg, label) as run:
        res = proc.run(command)  # the caller's argv, no shell
        rc, output = res.rc, (f"h quiet: {res.stderr}\n" if res.missing else res.out)
        run.rc = rc
    gate.record_slow_run(cfg, run)
    print(runs.report(cfg, label, rc, output))
    return rc


def main(cfg, argv: list[str]) -> int:
    cut = argv.index("--") if "--" in argv else len(argv)
    head, command = argv[:cut], argv[cut + 1 :]
    parser = argparse.ArgumentParser(prog="h quiet", description="run a command, log it, print the decision lines")
    parser.add_argument("--name", default="cmd")
    try:
        args = parser.parse_args(head)
    except SystemExit:
        return 2
    if not command:
        print("h quiet: give the command after `--`", file=sys.stderr)
        return 2
    return run(cfg, args.name, command)
