#!/usr/bin/env python3
"""SubagentStop hook: a shim. Files review verdicts via .harness/bin/commands/review/verdict.py. Always exits 0."""

import sys
from pathlib import Path

BIN = Path(__file__).resolve().parents[2] / ".harness" / "bin"
sys.path.insert(0, str(BIN))

try:
    from commands.review import verdict

    verdict.hook_main()
except Exception:  # the hook never blocks or breaks the session; `h verdict require` is the backstop
    pass
sys.exit(0)
