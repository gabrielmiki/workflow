"""Path policy for write tools, plus the one Bash check. The PreToolUse hook is a shim over ``main``.

Policy is **block with an auditable amendment**: an out-of-scope write is refused, and the
agent may buy a scope expansion with a written reason that is capped, recorded in the
ticket state, and mirrored into the handoff a human reads. A hard block alone produces
defensively inflated scopes; no block produces drift.

Two tiers:

* **Tier A**, ``paths.foundation``: denied to write tools in every session, ticket or not.
* **Tier B**, the harness machinery (built in, plus ``paths.extra_harness_paths``), and
  everything outside ``allowed_paths``: enforced only while a ticket is armed.

Invariants:

* **Inert unless armed, beyond Tier A.** No active ticket (or one that is neither
  ``in_progress`` nor ``in_review``) means only Tier A runs.
* **Deny wins.** The denylist is checked before ``allowed_paths`` and before amendments, so
  no scope or amendment can reach it. An agent that can widen its own guard has no guard.
  Where a path falls is ``scope.classify``; this module turns it into allow or block.
* **Fail closed.** A malformed payload while armed, a path outside the repo (other than
  this session's own scratchpad), an unreadable state file or an invalid config blocks.

Exit 0 allows the tool call; exit 2 blocks it and returns the message to the agent.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from core.rules import scope

#: Root of Claude Code's per-session scratchpads: <base>/<project>/<session_id>/scratchpad.
#: An armed run may write only into its own session's scratchpad. Tests rebind this.
SCRATCH_BASE = Path(f"/tmp/claude-{os.getuid()}") if hasattr(os, "getuid") else None  # noqa: S108

#: Tools that put bytes on disk. Bash is out of scope for *paths* on purpose: the amendment
#: channel and the signal store are Bash-invoked scripts. Writes Bash makes behind the guard's
#: back are caught after the fact by G0-scope (``h scopecheck``).
WRITE_TOOLS = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})

#: An armed run commits only through ``h commit``. Prose asking for that failed repeatedly,
#: each time through a new shell shape, so this matches ``git [global options] commit``
#: anywhere in a command line: after ``;``/``&&``/``|``, in a loop, behind env assignments
#: or ``-c``/``-C``.
GIT_COMMIT_RE = re.compile(
    r"(?:^|[\s;&|(`'\"])git(?:\s+(?:-[cC]\s+\S+|--?[\w-]+(?:=\S+)?))*\s+commit\b"
)

H = "python3 .harness/bin/h"


class GuardError(RuntimeError):
    """The guard cannot make a safe decision. Always resolved by blocking."""


# ── paths ────────────────────────────────────────────────────────────────────────────────


def rel_path(file_path: str, repo_root: Path) -> str | None:
    """Repo-relative POSIX path, or ``None`` if it escapes the repository."""
    if not file_path:
        return None
    candidate = Path(file_path)
    if not candidate.is_absolute():
        candidate = repo_root / candidate
    try:
        return candidate.resolve().relative_to(repo_root.resolve()).as_posix()
    except (ValueError, OSError):
        return None


def in_own_scratchpad(file_path: str, session_id: str) -> bool:
    """True iff ``file_path`` resolves inside THIS session's scratchpad. No session id, no exemption."""
    if SCRATCH_BASE is None or not file_path:
        return False
    if not session_id or session_id in {".", ".."} or "/" in session_id or "\\" in session_id:
        return False
    try:
        parts = Path(file_path).resolve().relative_to(SCRATCH_BASE.resolve()).parts
    except (ValueError, OSError):
        return False
    return len(parts) >= 4 and parts[1] == session_id and parts[2] == "scratchpad"


def is_project_memory(file_path: str) -> bool:
    """True iff ``file_path`` is in a Claude Code project memory dir. Selects a message only."""
    try:
        parts = Path(file_path).resolve().parts
    except (ValueError, OSError):
        return False
    return any(
        parts[i : i + 2] == (".claude", "projects") and parts[i + 3] == "memory"
        for i in range(len(parts) - 3)
    )


def _actor(payload: dict) -> str:
    agent_type = (payload.get("agent_type") or "").strip()
    if agent_type:
        return agent_type
    return (payload.get("agent_id") or "").strip() or "main session"


# ── decision ─────────────────────────────────────────────────────────────────────────────


def decide(payload: dict, cfg, state: dict | None) -> tuple[int, str]:
    """Pure decision: ``(exit_code, message)``. 0 allows, 2 blocks. No I/O."""
    tool = payload.get("tool_name", "")
    armed = scope.is_armed(state)
    ticket = (state or {}).get("ticket", "<ticket>")

    if tool == "Bash":
        command = (payload.get("tool_input") or {}).get("command") or ""
        if armed and GIT_COMMIT_RE.search(command):
            return 2, (
                f"BLOCKED — raw `git commit` while {ticket} is armed. Commit through the gated "
                "wrapper; it runs the configured light and typecheck gates and commits only "
                "when every check is green:\n"
                f"  {H} commit {ticket} -m '<message>' -- <file>…\n"
                "List the files explicitly; harness paths and -a are refused.\n"
                "If the phrase is only text (a grep pattern, a question, a heredoc body), pass that "
                "text through a file or stdin instead (e.g. `--question-file - < q.md`)."
            )
        return 0, ""
    if tool not in WRITE_TOOLS:
        return 0, ""

    raw = (payload.get("tool_input") or {}).get("file_path") or ""
    if not raw:
        if not armed:
            return 0, ""
        return 2, (
            f"BLOCKED — {tool} carried no file_path, so its scope against {ticket}'s "
            "allowed_paths cannot be checked. Refusing rather than guessing."
        )

    path = rel_path(raw, cfg.root)
    if path is None:
        if not armed or in_own_scratchpad(raw, payload.get("session_id") or ""):
            return 0, ""
        if is_project_memory(raw):
            return 2, (
                f"BLOCKED — {raw!r} is project memory. An armed run cannot write persistent "
                "cross-session instructions. Queue the lesson instead: add a line (file name "
                "+ one-line gist) to the handoff's '### Memory queue' under '## Post-mortem'. "
                "/ticket-pr-review applies the queue after finalize releases the ticket."
            )
        return 2, (
            f"BLOCKED — {raw!r} resolves outside the repository. A ticket run writes only "
            "inside the working tree or this session's own scratchpad."
        )

    placement = scope.classify(cfg, state, path)
    if placement.kind == scope.FOUNDATION:
        return 2, (
            f"BLOCKED — '{path}' is a project foundation file (matched '{placement.matched}'). It "
            "changes by a reviewed PR (an ADR where one applies), not by an in-session edit. "
            "If that change is intended, a human edits paths.foundation first."
        )

    if not armed:
        return 0, ""

    if placement.kind == scope.HARNESS:
        return 2, (
            f"BLOCKED — '{path}' is a harness path (matched '{placement.matched}') and cannot be amended "
            "from inside a ticket run: it is part of what constrains this run. Harness "
            "changes go through /harness-retro, outside the loop."
        )

    if placement.kind in (scope.EVIDENCE, scope.IN_SCOPE):
        return 0, ""

    used = state.get("counters", {}).get("amendments", 0)
    cap = cfg.caps["amendments"]
    return 2, (
        f"BLOCKED — '{path}' is outside {ticket} allowed_paths ({_actor(payload)} via {tool}).\n"
        f"Scope: {', '.join(state.get('allowed_paths', [])) or '(none)'}\n"
        f"Amendments used: {used}/{cap}.\n\n"
        "If an AC genuinely requires this file, buy an audited scope expansion:\n"
        f"  {H} state amend {ticket} \\\n"
        "    --glob '<narrowest glob covering it>' \\\n"
        "    --reason '<which AC needs it and why the original scope could not know>' \\\n"
        "    [--break <id>]   # several files fixing ONE break share one budget slot\n\n"
        "Otherwise this is scope drift: fix the scope, not the code."
    )


def commit_kind(command: str) -> str:
    """Why a raw-commit block fired, for the record only (it never changes what is allowed).

    ``amend``: rewriting a commit (``--amend``, or a rebase that runs one). ``quoted``: the phrase
    sits inside an open quote or a heredoc body, so it is probably text, not a command.
    ``plain``: anything else. The command text itself is never recorded: it can carry secrets.
    """
    match = GIT_COMMIT_RE.search(command)
    if not match:
        return "plain"
    if "--amend" in command[match.end():] or re.search(r"\brebase\b", command):
        return "amend"
    start = command.index("git", match.start())
    before = command[:start]
    if before.count("'") % 2 or before.count('"') % 2:
        return "quoted"
    heredoc = command.find("<<")
    if 0 <= heredoc < start and "\n" in command[heredoc:start]:
        return "quoted"
    return "plain"


def _home() -> str | None:
    """The user's home without its trailing ``/``, read now: ``HOME``, or the account's home when ``HOME`` is unset or
    empty. ``None`` for a home that is not absolute or is only ``/``: such a home names nobody."""
    home = os.environ.get("HOME") or ""
    if not home:
        try:
            import pwd

            home = pwd.getpwuid(os.getuid()).pw_dir or ""
        except (ImportError, KeyError, AttributeError):
            return None
    if not home.startswith("/") or not home.strip("/"):
        return None
    return home.rstrip("/")


def redact_home(path: str) -> str:
    """``path`` with the home written as ``~``, also in the dashed form Claude Code names its folders with (every
    character but an ASCII letter or digit made ``-``): ``/home/al/x`` → ``~/x``, ``/tmp/c/-home-al-repo/x`` →
    ``/tmp/c/-~-repo/x``. Only a whole home is replaced; the text is not resolved. The signal store is committed,
    and a home path names the user (#124)."""
    home = _home()
    if home is None:
        return path
    path = re.sub(re.escape(home) + r"(?=/|$)", "~", path)
    dashed = re.sub(r"[^A-Za-z0-9]", "-", home)
    return re.sub(r"(?:^|(?<=[/-]))" + re.escape(dashed) + r"(?=[-/]|$)", "-~", path)


def block_detail(payload: dict, cfg, state: dict | None) -> tuple[str, str]:
    """``(path, reason)`` recorded for a block that ``decide`` made with this ``state``.

    The reason comes from ``scope.classify``, never from the message text. Outside-repo blocks
    and in-repo blocks keep their path, with the home written as ``~`` (``redact_home``); the message keeps it raw.
    """
    if payload.get("tool_name") == "Bash":
        return "<git commit>", "raw_commit:" + commit_kind((payload.get("tool_input") or {}).get("command") or "")
    raw = (payload.get("tool_input") or {}).get("file_path") or ""
    path = rel_path(raw, cfg.root)
    if path is None:
        return (redact_home(raw) if raw else "<no file_path>"), "outside_repo"
    kind = scope.classify(cfg, state, path).kind  # the real path decides; the recorded one is redacted
    return redact_home(path), kind if kind in (scope.FOUNDATION, scope.HARNESS) else scope.OUT_OF_SCOPE


# ── I/O shell ────────────────────────────────────────────────────────────────────────────


def load_state(cfg) -> dict | None:
    """The armed ticket's state, or ``None`` if no ticket is armed.

    Deliberately not ``state.read``: that pulls in ``signals``, and this runs on every write.
    It raises its own ``GuardError`` so ``main`` can fail closed.

    An absent pointer or state file means "not running a ticket". A *present* but
    unreadable state file means a run is in flight with unknown scope: that raises.
    """
    if not cfg.active_ptr.is_file():
        return None
    ticket = cfg.find_ticket(cfg.active_ptr.read_text(encoding="utf-8"))
    if not ticket:
        return None
    state_file = cfg.state_dir / f"{ticket}.json"
    if not state_file.is_file():
        return None
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GuardError(f"ticket state {state_file} is unreadable: {exc}") from exc
    if not isinstance(state, dict):
        raise GuardError(f"ticket state {state_file} is not a JSON object")
    return state


def _emit_block(cfg, state: dict, payload: dict, path: str, reason: str) -> None:
    """Record the block as a signal. Best effort: telemetry never breaks the guard."""
    try:
        from core.records import signals

        signals.emit(
            cfg,
            "scope_block",
            state.get("ticket", "-"),
            phase=state.get("phase"),
            detail={
                "path": path,
                "reason": reason,
                "tool": payload.get("tool_name", ""),
                "agent_id": payload.get("agent_id", ""),
                "agent_type": payload.get("agent_type", ""),
                "amendments_used": state.get("counters", {}).get("amendments", 0),
            },
            session_id=payload.get("session_id") or None,
        )
    except Exception:
        return


def _broken_config(payload: dict, start: Path, exc: Exception) -> tuple[int, str]:
    """No trustworthy config: block every write tool except the one that fixes the config."""
    if payload.get("tool_name") not in WRITE_TOOLS:
        return 0, ""
    raw = (payload.get("tool_input") or {}).get("file_path") or ""
    target = Path(raw) if Path(raw).is_absolute() else start / raw
    try:
        if raw and target.resolve().as_posix().endswith("/.harness/config.toml"):
            return 0, ""
    except OSError:
        pass
    return 2, (
        f"BLOCKED — the harness config is invalid ({exc}), so the path policy is unknown. "
        "Fix .harness/config.toml first (python3 .harness/bin/h config check); writes to it "
        "are still allowed."
    )


def main(stdin=None) -> int:
    from core.records import config

    try:
        payload = json.loads((stdin or sys.stdin).read() or "{}")
        if not isinstance(payload, dict):
            raise ValueError("payload is not an object")
    except (json.JSONDecodeError, ValueError, OSError):
        return 0  # not a decision we can make; Tier A needs a path we do not have

    start = Path(payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    try:
        cfg = config.load(config.find_root(start))
    except config.ConfigError as exc:
        code, message = _broken_config(payload, start, exc)
        if code:
            print(message, file=sys.stderr)
        return code

    try:
        state = load_state(cfg)
    except GuardError as exc:
        print(f"BLOCKED — {exc} Refusing writes until the ticket state is valid.", file=sys.stderr)
        return 2

    code, message = decide(payload, cfg, state)
    if code != 0:
        print(message, file=sys.stderr)
        if state is not None:
            try:  # telemetry: a failure here must never turn the refusal into a crash, which allows the write
                path, reason = block_detail(payload, cfg, state)
            except Exception:
                path = reason = None
            if reason is not None:
                _emit_block(cfg, state, payload, path, reason)
    return code
