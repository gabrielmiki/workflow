"""The AC test runner: ``[ac] run`` and ``[mutant] run``, and when a run ran no test at all.

G0 (``h trace``, and through it ``h commit``) runs an AC's tagged files; ``h mutant`` runs one
test before and after a saved break. Both ask this module, so a run is read one way:

* **No test ran is never green.** A run ran nothing when its exit code is in
  ``[ac] no_tests_exit_codes`` (pytest's 5) or its output matches ``[ac] no_tests_patterns`` (for
  runners that exit 0, e.g. ``'no test files'``).
* **The same placeholders.** ``{ticket}`` in both; ``{files}`` (absolute paths) for G0; ``{test}``
  and ``{root}`` (the real checkout) for the mutant.
* ``[mutant] run`` (with ``{test}``) defaults to ``[ac] run`` with ``{files}`` as the test's
  absolute path in the worktree. ``fail_exit_codes`` (default ``[1]``) mean "a test failed";
  ``timeout`` (seconds, default 600).
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import proc

TAIL_LINES = 8


class RunnerError(ValueError):
    pass


def _ac(cfg) -> dict:
    return cfg.raw.get("ac") or {}


def _ran_nothing(cfg, rc: int | None, out: str) -> bool:
    ac = _ac(cfg)
    return rc in set(ac.get("no_tests_exit_codes", [])) or any(
        re.search(pattern, out, re.MULTILINE) for pattern in ac.get("no_tests_patterns", []))


def run_files(cfg, ticket: str, files: list[str]) -> tuple[int | None, bool, str]:
    """G0's run of an AC's tagged files, from the checkout: ``(rc, no_tests, output)``. No files
    to run is "no tests", never green."""
    if not files:
        return None, True, "no AC-tagged test files to run"
    command = _ac(cfg).get("run")
    if not isinstance(command, str) or "{files}" not in command:
        raise RunnerError("ac.run must be a command containing {files}")
    abs_files = [cfg.root / f for f in sorted(set(files))]
    rc, out = proc.sh(proc.fill(command, files=proc.quote(abs_files), ticket=ticket), cfg.root)
    return rc, _ran_nothing(cfg, rc, out), out


def mutant_settings(cfg) -> dict | None:
    """The mutant's runner, or None when neither ``[mutant] run`` nor ``[ac] run`` gives one."""
    raw = cfg.raw.get("mutant") or {}
    ac_run = _ac(cfg).get("run")
    run = raw.get("run") or (ac_run.replace("{files}", "{test}") if ac_run else "")
    if "{test}" not in run:
        return None
    # `[ac] run` gets absolute paths from h trace (its command may `cd` first), so the default does too.
    return {"run": run, "fail": set(raw.get("fail_exit_codes", [1])), "timeout": raw.get("timeout", 600),
            "absolute": not raw.get("run")}


def run_test(cfg, ticket: str, test: str, worktree: Path, env: dict | None = None) -> dict:
    """One test id run from ``worktree``: ``rc``, ``no_tests``, ``failed`` (a test failed: a
    fail exit code and some test ran) and the output's last lines."""
    conf = mutant_settings(cfg)
    if conf is None:
        raise RunnerError("set [mutant] run (a command with {test}) or [ac] run (with {files})")
    target = str(worktree / test) if conf["absolute"] else test
    command = proc.fill(conf["run"], test=shlex.quote(target), root=shlex.quote(str(cfg.root)), ticket=ticket)
    rc, out = proc.sh(command, worktree, timeout=conf["timeout"], env=env)
    no_tests = _ran_nothing(cfg, rc, out)
    lines = [line for line in out.splitlines() if line.strip()]
    return {"rc": rc, "no_tests": no_tests, "failed": rc in conf["fail"] and not no_tests,
            "tail": lines[-TAIL_LINES:]}
