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
* **Checked here.** :func:`settings` is the one check of these values; ``h config`` runs it.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from core.tools import proc

TAIL_LINES = 8


class RunnerError(ValueError):
    """The runner is not configured, or configured wrong. ``h config`` reports it through
    :func:`settings`; ``h trace`` and ``h mutant`` refuse with it."""


def _exit_codes(raw: dict, key: str, where: str, default: list, positive: bool = False) -> frozenset[int]:
    codes = raw.get(key, default)
    if not isinstance(codes, list) or not all(isinstance(c, int) and not isinstance(c, bool) for c in codes) \
            or (positive and (not codes or min(codes) < 1)):
        raise RunnerError(f"{where}.{key} must be a list of {'positive ' if positive else ''}exit codes")
    return frozenset(codes)


def settings(cfg) -> dict:
    """``[ac]``'s runner and ``[mutant]``, checked. ``h config`` and preflight run this (through
    ``configcmd.section_errors``), not ``config.load``: a bad runner must not block every write.

    ``run`` (``[ac] run``, or None), ``no_tests_codes``, ``no_tests_patterns`` (compiled) and
    ``mutant``: ``{run, fail, timeout, absolute}``, or None when neither section gives a runner."""
    ac = cfg.raw.get("ac") or {}
    run = ac.get("run")
    if run is not None and (not isinstance(run, str) or "{files}" not in run):
        raise RunnerError("ac.run must be a command containing {files}")
    patterns = ac.get("no_tests_patterns", [])
    if not isinstance(patterns, list) or not all(isinstance(p, str) and p.strip() for p in patterns):
        raise RunnerError("ac.no_tests_patterns must be a list of non-empty strings")
    compiled = []
    for pattern in patterns:
        try:
            compiled.append(re.compile(pattern, re.MULTILINE))
        except re.error as exc:
            raise RunnerError(f"ac.no_tests_patterns entry {pattern!r} is not a valid regex: {exc}") from exc
    out = {"run": run, "no_tests_codes": _exit_codes(ac, "no_tests_exit_codes", "ac", []),
           "no_tests_patterns": tuple(compiled), "mutant": None}

    mutant = cfg.raw.get("mutant", {})
    if not isinstance(mutant, dict):
        raise RunnerError("[mutant] must be a table")
    own = mutant.get("run")
    if own is not None and (not isinstance(own, str) or "{test}" not in own):
        raise RunnerError("mutant.run must be a command containing {test}")
    fail = _exit_codes(mutant, "fail_exit_codes", "mutant", [1], positive=True)
    timeout = mutant.get("timeout", 600)
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise RunnerError("mutant.timeout must be a positive number of seconds")
    if own or run:
        # `[ac] run` gets absolute paths from h trace (its command may `cd` first), so the default does too.
        out["mutant"] = {"run": own or run.replace("{files}", "{test}"), "fail": fail, "timeout": timeout,
                         "absolute": not own}
    return out


def mutant_runner(cfg) -> dict:
    """``settings(cfg)``, refused with RunnerError when it gives the mutant no runner."""
    conf = settings(cfg)
    if conf["mutant"] is None:
        raise RunnerError("set [mutant] run (a command with {test}) or [ac] run (with {files})")
    return conf


def _ran_nothing(conf: dict, rc: int | None, out: str) -> bool:
    return rc in conf["no_tests_codes"] or any(p.search(out) for p in conf["no_tests_patterns"])


def run_files(cfg, ticket: str, files: list[str]) -> tuple[int | None, bool, str]:
    """G0's run of an AC's tagged files, from the checkout: ``(rc, no_tests, output)``. No files
    to run is "no tests", never green."""
    conf = settings(cfg)
    if not files:
        return None, True, "no AC-tagged test files to run"
    if conf["run"] is None:
        raise RunnerError("ac.run must be a command containing {files}")
    abs_files = [cfg.root / f for f in sorted(set(files))]
    rc, out = proc.sh(proc.fill(conf["run"], files=proc.quote(abs_files), ticket=ticket), cfg.root)
    return rc, _ran_nothing(conf, rc, out), out


def run_test(cfg, ticket: str, test: str, worktree: Path, env: dict | None = None) -> dict:
    """One test id run from ``worktree``: ``rc``, ``no_tests``, ``failed`` (a test failed: a
    fail exit code and some test ran) and the output's last lines."""
    conf = mutant_runner(cfg)
    runner = conf["mutant"]
    target = str(worktree / test) if runner["absolute"] else test
    command = proc.fill(runner["run"], test=shlex.quote(target), root=shlex.quote(str(cfg.root)), ticket=ticket)
    rc, out = proc.sh(command, worktree, timeout=runner["timeout"], env=env)
    no_tests = _ran_nothing(conf, rc, out)
    lines = [line for line in out.splitlines() if line.strip()]
    return {"rc": rc, "no_tests": no_tests, "failed": rc in runner["fail"] and not no_tests,
            "tail": lines[-TAIL_LINES:]}
