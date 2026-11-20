"""Generate ``.claude/settings.json`` from ``config.toml`` so the two never drift.

Every harness script sits behind one entry point, so one allow rule covers them all.
Project-local extras belong in ``.claude/settings.local.json``, which this never touches.
``--check`` exits 1 when the file on disk differs from what config would produce.
"""

from __future__ import annotations

import json
import sys

ENTRY_ALLOW = "Bash(python3 .harness/bin/h:*)"
WRITE_MATCHER = "Edit|Write|MultiEdit|NotebookEdit|Bash"
HOOK_DIR = '"$CLAUDE_PROJECT_DIR/.claude/hooks'


def build(cfg) -> dict:
    return {
        "permissions": {
            "allow": [ENTRY_ALLOW, *[f"Bash({a}:*)" for a in cfg.allow]],
            "deny": [f"Bash({d}:*)" for d in cfg.deny],
        },
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": WRITE_MATCHER,
                    "hooks": [{"type": "command", "command": f'python3 {HOOK_DIR}/pretooluse.py"'}],
                }
            ],
            "SubagentStop": [
                {"hooks": [{"type": "command", "command": f'python3 {HOOK_DIR}/subagent_stop.py"'}]}
            ],
        },
    }


def render_text(cfg) -> str:
    return json.dumps(build(cfg), indent=2) + "\n"


def main(cfg, argv: list[str]) -> int:
    target = cfg.root / ".claude" / "settings.json"
    text = render_text(cfg)
    if "--check" in argv:
        current = target.read_text(encoding="utf-8") if target.is_file() else ""
        if current != text:
            print(f"h render: {target} is out of date; run `h render`", file=sys.stderr)
            return 1
        print("settings.json is up to date")
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target.relative_to(cfg.root)}")
    return 0
