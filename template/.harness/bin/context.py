"""Context hooks: compaction made safe and countable, context size measured.

The model cannot run ``/compact``: only the user or autocompact can. So whatever has to happen
around a compaction is done here, by the harness, on three Claude Code events (``h render``
wires them through the ``.claude/hooks/context.py`` shim):

* ``PreCompact`` (manual or auto): append a ``compaction`` signal ``{trigger, phase, tokens}``.
  Inside a window whose work is not yet on disk (G1's evaluator iterations; a published review
  whose dispositions are not recorded) it also warns on stderr and marks ``unsafe``. It never
  blocks: compacting is the user's decision, and a refused compaction near the limit is worse.
* ``SessionStart`` with source ``compact``: append ``compaction_resumed`` and print the armed
  ticket's phase and status plus the handoff's ``Current state`` and ``Next steps``. SessionStart
  output is added to the new context, so the summary is re-grounded on disk state, not memory.
* ``PostToolUse`` on a Bash call running ``h state set-phase`` (or ``init``): append a
  ``context_size`` signal ``{phase, tokens}``, read from the transcript's last assistant usage,
  so a retro sees which phase fills the context.

With no ticket armed, the records go to ``.harness/run/logs/compactions.jsonl`` (gitignored),
never to the committed store: they belong to no ticket. Best-effort everywhere: the hook
always exits 0.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import signals
import state as state_mod

RESUME_SECTIONS = ("Current state", "Next steps")
MAX_LINES = 40
_SET_PHASE_RE = re.compile(r"\bh\s+state\s+(set-phase|init)\b")


def unarmed_log(cfg) -> Path:
    return cfg.run_dir / "logs" / "compactions.jsonl"


def _armed(cfg) -> tuple[str | None, dict]:
    ticket = state_mod.active_ticket(cfg)
    if not ticket:
        return None, {}
    try:
        return ticket, state_mod.read(cfg, ticket) or {}
    except Exception:
        return ticket, {}


def context_tokens(transcript: str | None) -> int | None:
    """Tokens in context at the last assistant turn: input + cache read + cache creation."""
    if not transcript:
        return None
    usage = None
    try:
        with open(transcript, encoding="utf-8") as fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                found = (entry.get("message") or {}).get("usage") if isinstance(entry, dict) else None
                if isinstance(found, dict):
                    usage = found
    except OSError:
        return None
    if usage is None:
        return None
    keys = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return sum(int(usage.get(k) or 0) for k in keys)


def unsafe_window(state: dict) -> str | None:
    """Why compacting now risks losing work that is not on disk, or None."""
    if str(state.get("phase") or "").startswith("g1"):
        return "inside G1: the evaluator iteration and its findings are not on disk yet"
    review = state.get("review") or {}
    if review.get("outcome") == "published" and "dispositions" not in review:
        return "between the review and dispose: the judgements are not recorded yet"
    return None


def _emit(cfg, kind: str, ticket: str | None, phase: str, detail: dict, payload: dict) -> None:
    signals.emit(cfg, kind, ticket or "-", phase=phase or None, detail=detail,
                 session_id=payload.get("session_id") or None,
                 store=None if ticket else unarmed_log(cfg))


def pre_compact(cfg, payload: dict) -> None:
    ticket, state = _armed(cfg)
    phase = state.get("phase") or ""
    detail = {"trigger": payload.get("trigger") or "", "phase": phase,
              "tokens": context_tokens(payload.get("transcript_path"))}
    why = unsafe_window(state) if ticket else None
    if why:
        detail["unsafe"] = True
        print(f"context hook: compacting {ticket} {why}. Prefer the checkpoints in /ticket-run "
              "(C1 after the approval, C3 after G2 green, C4 after the merge).", file=sys.stderr)
    _emit(cfg, "compaction", ticket, phase, detail, payload)


def _sections(text: str, names: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    lines = text.splitlines()
    for name in names:
        start = next((i for i, line in enumerate(lines) if line.strip() == f"## {name}"), None)
        if start is None:
            continue
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        out += lines[start:end]
    return out


def session_start(cfg, payload: dict) -> str:
    """Returns what was printed (for tests)."""
    if payload.get("source") != "compact":
        return ""
    ticket, state = _armed(cfg)
    phase = state.get("phase") or ""
    _emit(cfg, "compaction_resumed", ticket, phase, {"phase": phase}, payload)
    if not ticket:
        return ""
    handoff = state.get("handoff") or ""
    lines = [
        f"[context hook] Resumed after a compaction. Armed ticket {ticket}: "
        f"phase {phase or '?'}, status {state.get('status') or '?'}.",
        f"Handoff: {handoff or '(none recorded)'}. Disk state wins over the summary; "
        f"`python3 .harness/bin/h state show {ticket}` for counters and scope.",
    ]
    body = ""
    if handoff:
        path = Path(handoff) if Path(handoff).is_absolute() else cfg.root / handoff
        try:
            body = path.read_text(encoding="utf-8")
        except OSError:
            body = ""
    resume = _sections(body, RESUME_SECTIONS)
    budget = MAX_LINES - len(lines) - 1
    if len(resume) > budget:
        resume = [*resume[:budget], f"… (truncated; read {handoff})"]
    text = "\n".join(lines + resume)
    print(text)
    return text


def post_tool_use(cfg, payload: dict) -> None:
    command = str((payload.get("tool_input") or {}).get("command") or "")
    if payload.get("tool_name") != "Bash" or not _SET_PHASE_RE.search(command):
        return
    ticket, state = _armed(cfg)
    if not ticket:
        return
    phase = state.get("phase") or ""
    _emit(cfg, "context_size", ticket, phase,
          {"phase": phase, "tokens": context_tokens(payload.get("transcript_path"))}, payload)


HANDLERS = {"PreCompact": pre_compact, "SessionStart": session_start, "PostToolUse": post_tool_use}


def hook_main(stdin=None) -> int:
    try:
        payload = json.loads((stdin or sys.stdin).read() or "{}")
        if not isinstance(payload, dict):
            return 0
        handler = HANDLERS.get(str(payload.get("hook_event_name")))
        if handler is None:
            return 0
        import config

        start = Path(payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
        handler(config.load(config.find_root(start)), payload)
    except Exception as exc:  # telemetry never breaks a session
        print(f"context hook: {exc}", file=sys.stderr)
    return 0
