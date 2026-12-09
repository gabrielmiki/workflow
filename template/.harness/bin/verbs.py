"""The verb table behind ``h``: which module runs each ``h <verb>`` (ADR-0005, move 4).

``h`` (Entry) only sets up ``sys.path`` and calls :func:`main`; this module (Commands) loads the
config, runs ``h config`` and ``h selftest`` itself and hands every other verb to its command
module. ``guard`` and ``subagent-stop`` are dispatched before any config is loaded, so the
PreToolUse hook still decides when the config is broken.
"""

from __future__ import annotations

import sys
from pathlib import Path

import config

BIN = Path(__file__).resolve().parent

USAGE = """The harness entry point: ``python3 .harness/bin/h <verb> …``. One entry point, one permission rule.

Verbs: config · state · signal · guard · render · selftest
       trace (G0) · commit · scopecheck (G0-scope) · verdict · preflight
       ticket · gate (G0b, G2, security) · cycle
       review (cross-family PR review) · quiet (run a noisy command, log it, print the decision lines)
       mutant (show that a pin fails on a saved broken variant) · audit (check the run's gate claims)
       fleet (parallel /ticket-run workers under one lead session)"""


def _cfg():
    try:
        return config.load()
    except config.ConfigError as exc:
        print(f"h: invalid config: {exc}", file=sys.stderr)
        sys.exit(2)


def main(argv: list[str]) -> int:
    if not argv or argv[0] in {"-h", "--help", "help"}:
        print(USAGE)
        return 0
    verb, rest = argv[0], argv[1:]

    if verb == "guard":  # the PreToolUse hook: must work even when the config is broken
        import guard

        return guard.main()
    if verb == "subagent-stop":  # the SubagentStop hook: always exits 0
        import verdict

        return verdict.hook_main()
    if verb == "selftest":
        import os
        import unittest

        os.environ["HARNESS_SELFTEST"] = "1"  # G2 skips its own selftest step inside the suite
        root = BIN.parent / "tests"
        suite = unittest.defaultTestLoader.discover(str(root), top_level_dir=str(root))
        result = unittest.TextTestRunner(verbosity=1 if "-q" in rest else 2).run(suite)
        return 0 if result.wasSuccessful() else 1
    if verb == "config":
        cfg = _cfg()
        if rest[:1] == ["show"]:
            import json

            print(json.dumps(cfg.raw, indent=2, default=str))
            return 0
        import cycle

        errors = cycle.section_errors(cfg)
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        if errors:
            return 2
        for warning in config.check(cfg):
            print(f"warning: {warning}")
        print(f"config ok: {cfg.name}")
        return 0
    if verb == "state":
        if rest[:1] == ["set-status"]:
            import status

            return status.main(_cfg(), rest[1:])
        import statecmd

        return statecmd.main(_cfg(), rest)
    if verb == "signal":
        if rest[:1] == ["summary"]:
            import retro

            return retro.main(_cfg(), rest[1:])
        import signalcmd

        return signalcmd.main(_cfg(), rest)
    if verb == "review" and rest[:1] == ["canary"]:
        import canary

        return canary.main(_cfg(), rest[1:])
    if verb == "preflight":
        import cycle
        import preflight

        cfg = _cfg()
        return preflight.main(cfg, rest, cycle.section_errors(cfg))
    if verb == "render":
        import render

        return render.main(_cfg(), rest)
    modules = {"trace": "actrace", "commit": "commit", "scopecheck": "scopecheck",
               "verdict": "verdict",
               "ticket": "ticket", "gate": "gate", "cycle": "cycle",
               "review": "review", "quiet": "quiet", "mutant": "mutant", "audit": "audit",
               "fleet": "fleet"}
    if verb in modules:
        import importlib

        return importlib.import_module(modules[verb]).main(_cfg(), rest)

    print(f"h: unknown verb {verb!r}\n\n{USAGE}", file=sys.stderr)
    return 2

