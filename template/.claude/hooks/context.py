#!/usr/bin/env python3
"""PreCompact / SessionStart(compact) / PostToolUse hook: a shim for .harness/bin/context.py. Always exits 0."""

import sys
from pathlib import Path

BIN = Path(__file__).resolve().parents[2] / ".harness" / "bin"
sys.path.insert(0, str(BIN))

try:
    import context

    context.hook_main()
except Exception:  # telemetry never blocks or breaks the session
    pass
sys.exit(0)
