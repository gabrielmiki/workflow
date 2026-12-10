"""The verb table behind ``h``: which module runs each ``h <verb>`` (ADR-0005, move 4).

``h`` (Entry) only sets up ``sys.path`` and calls :func:`main`; this module (Commands) loads the
config, runs ``h selftest`` itself and hands every other verb to its command module through one
table, :data:`COMMANDS`. ``guard`` and ``subagent-stop`` are dispatched before any config is
loaded, so the PreToolUse hook still decides when the config is broken.
"""

from __future__ import annotations

import sys
from pathlib import Path

from core.records import config

BIN = Path(__file__).resolve().parent

USAGE = """The harness entry point: ``python3 .harness/bin/h <verb> …``. One entry point, one permission rule.

Verbs: config · state · signal · guard · render · selftest
       trace (G0) · commit · scopecheck (G0-scope) · verdict · preflight
       ticket · gate (G0b, G2, security) · cycle
       review (cross-family PR review) · quiet (run a noisy command, log it, print the decision lines)
       mutant (show that a pin fails on a saved broken variant) · audit (check the run's gate claims)
       fleet (parallel /ticket-run workers under one lead session)"""


#: ``h <verb>`` → the command module whose ``main(cfg, rest)`` runs it. A two-word key is a
#: sub-verb run by another module, which gets the arguments after the sub-verb.
#: ``tools/module_view.py`` reads this table as imports, so the group order checks it.
COMMANDS = {
    "config": "configcmd",
    "state": "statecmd", "state set-status": "status",
    "signal": "signalcmd", "signal summary": "retro",
    "review": "review", "review canary": "canary",
    "render": "render", "trace": "actrace", "commit": "commit", "scopecheck": "scopecheck",
    "verdict": "verdict", "ticket": "ticket", "gate": "gate", "cycle": "cycle",
    "quiet": "quiet", "mutant": "mutant", "audit": "audit", "fleet": "fleet",
}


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
    if verb == "preflight":  # its config errors come from configcmd, which preflight may not import
        import configcmd
        import preflight

        cfg = _cfg()
        return preflight.main(cfg, rest, configcmd.section_errors(cfg))
    sub = f"{verb} {rest[0]}" if rest else None
    key = sub if sub in COMMANDS else verb
    if key in COMMANDS:
        import importlib

        args = rest[1:] if key == sub else rest
        return importlib.import_module(COMMANDS[key]).main(_cfg(), args)

    print(f"h: unknown verb {verb!r}\n\n{USAGE}", file=sys.stderr)
    return 2

