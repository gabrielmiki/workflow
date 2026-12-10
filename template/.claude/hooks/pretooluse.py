#!/usr/bin/env python3
"""PreToolUse hook: a shim. All policy lives in .harness/bin/commands/hooks/guard.py. Exit 2 blocks."""

import sys
from pathlib import Path

BIN = Path(__file__).resolve().parents[2] / ".harness" / "bin"
sys.path.insert(0, str(BIN))

try:
    from commands.hooks import guard
except Exception as exc:  # the guard itself is missing or broken: fail closed for writes
    print(f"BLOCKED — the harness guard cannot load ({exc}).", file=sys.stderr)
    sys.exit(2)

sys.exit(guard.main())
