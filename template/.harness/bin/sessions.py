"""Agent sessions, behind one interface: the agent CLI (``ClaudeCode``) and the terminal its
interactive sessions live in (tmux).

``h cycle`` starts one headless session (``headless``), ``h preflight`` asks whether a headless
session will honour the project's allow rules (``headless_trust_warning``), and ``h fleet``
starts interactive workers in tmux windows (``interactive``, ``open_window``), types into them
(``type_line``, ``press``, ``compact``, ``interrupt_key``), reads their screens (``capture``,
``on_trust_dialog``) and their transcripts (``transcripts``).

A second agent tool is a second class with the same members, chosen in ``agent``; ``fleet``,
``cycle`` and ``preflight`` only call these. The review's sessions are not here: they already run
through the ``[review]`` command templates, which name any CLI.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import time
from pathlib import Path

PROJECTS_DIR = Path.home() / ".claude" / "projects"
CLAUDE_CONFIG = Path.home() / ".claude.json"
#: Claude Code's workspace-trust dialog, as a worker's pane shows it before anything else.
TRUST_DIALOG = re.compile(r"Yes, I trust this folder|Is this a project you created or one you trust")


def _claude_state_file() -> Path:
    """Where Claude Code keeps per-project trust: ``$CLAUDE_CONFIG_DIR/.claude.json`` or ``~/.claude.json``."""
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(base) / ".claude.json" if base else Path.home() / ".claude.json"


class ClaudeCode:
    """Claude Code: ``claude -p`` headless, ``claude`` interactive in a tmux window."""

    label = "Claude Code"
    #: The worker's own settings on top of the slot's: no guessed next prompt in an unwatched window.
    env = {"CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION": "false"}
    compact = "/compact"
    interrupt_key = "Escape"

    def __init__(self, command: str = "claude"):
        self.command = command  # an executable, or a command with its own arguments
        self.executable = shlex.split(command)[0] if command.strip() else command

    def headless(self, prompt: str, *, permission_mode: str, max_turns: int, settings_path: str) -> list[str]:
        """One unattended run. The project's ``.claude/settings.json`` is passed explicitly with
        ``--settings``: a headless ``claude -p`` ignores a project's ``permissions.allow`` until the
        workspace has been trusted in an interactive session, and then every allowed command, ``h``
        itself included, waits for an approval nobody can give. The hooks run either way; only the
        allow rules depend on it."""
        return [*shlex.split(self.command), "-p", prompt, "--permission-mode", permission_mode,
                "--max-turns", str(max_turns), "--settings", settings_path]

    def interactive(self, *, root: Path, cwd, model: str, effort: str, permission_mode: str,
                    system_prompt: str, prompt: str, resume: bool) -> str:
        """A worker's command line: the same model, effort, mode and rules at spawn and relaunch;
        ``resume`` continues the slot's last conversation."""
        head = shlex.split(self.command)
        if model:
            head += ["--model", model]
        if effort:
            head += ["--effort", effort]
        head += ["--permission-mode", permission_mode]
        head += ["--settings", json.dumps(self.worker_settings(root, cwd), sort_keys=True)]
        tail = ["--continue", prompt] if resume else [prompt]
        return shlex.join([*head, "--append-system-prompt", system_prompt, *tail])

    def worker_settings(self, root: Path, cwd) -> dict:
        """Added to the slot's own settings: no prompt suggestions, and, for a slot inside the main
        checkout, the main checkout's own ``CLAUDE.md`` excluded. Claude Code 2.1.332 already stops
        at the slot's worktree root (checked with ``/context``); the exclusion keeps it so if a
        version reads the folders above it, since the main checkout may be on an older commit."""
        extra: dict = {"promptSuggestionEnabled": False}
        root = root.resolve()
        if Path(cwd).resolve().is_relative_to(root):
            extra["claudeMdExcludes"] = [str(root / "CLAUDE.md"), str(root / "CLAUDE.local.md"),
                                         str(root / ".claude" / "CLAUDE.md")]
        return extra

    def trusted(self, path: Path) -> bool | None:
        """Has Claude Code's trust dialog been accepted for ``path`` or a folder above it?

        Read from Claude Code's own record, never written. ``None`` when the record cannot be read.
        """
        try:
            projects = json.loads(CLAUDE_CONFIG.read_text(encoding="utf-8")).get("projects") or {}
        except (OSError, json.JSONDecodeError, AttributeError):
            return None
        here = Path(path).resolve()
        for folder in (here, *here.parents):
            if (projects.get(str(folder)) or {}).get("hasTrustDialogAccepted"):
                return True
        return False

    def headless_trust_warning(self, root: Path) -> str | None:
        """A warning when ``root`` is not a trusted workspace: an untrusted one drops the project's
        allow rules in headless runs. ``None`` when trusted, or when ``claude`` is not installed."""
        if shutil.which("claude") is None:
            return None
        try:
            projects = json.loads(_claude_state_file().read_text(encoding="utf-8")).get("projects") or {}
        except (OSError, ValueError, AttributeError):
            projects = {}
        entry = projects.get(str(root.resolve())) or projects.get(str(root)) or {}
        if isinstance(entry, dict) and entry.get("hasTrustDialogAccepted") is True:
            return None
        return ("  warn this checkout is not a trusted Claude Code workspace: headless `claude -p` "
                "ignores .claude/settings.json allow rules (h cycle passes --settings; "
                "otherwise run `claude` here once and accept the trust dialog)")

    def on_trust_dialog(self, screen: str) -> bool:
        return bool(TRUST_DIALOG.search(screen))

    def transcripts(self, cwd) -> list[Path]:
        """The session transcripts of ``cwd``: their times say when the worker last wrote."""
        return list((PROJECTS_DIR / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))).glob("*.jsonl"))


def agent(command: str = "claude") -> ClaudeCode:
    """The agent tool. The one place an adapter is chosen."""
    return ClaudeCode(command)


# ── the terminal: tmux ───────────────────────────────────────────────────────────────


def _run(argv) -> tuple[int, str]:
    try:
        res = subprocess.run([str(a) for a in argv], capture_output=True, text=True,  # noqa: S603
                             timeout=600, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)
    return res.returncode, (res.stdout or "") + (res.stderr or "")


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _one_line(text: str) -> str:
    return " ".join(str(text).split())


def windows() -> set[str]:
    """The ids of every tmux window alive."""
    rc, out = _run(["tmux", "list-windows", "-a", "-F", "#{window_id}"])
    return set(out.split()) if rc == 0 else set()


def open_window(session: str, name: str, cwd, env: dict, command: str) -> tuple[int, str]:
    """A detached window of ``session`` (the session too, if it is not there) running ``command``
    in ``cwd``; the output's last line is the window id."""
    has_session, _ = _run(["tmux", "has-session", "-t", session])
    opener = (["tmux", "new-window", "-d", "-t", f"{session}:"] if has_session == 0
              else ["tmux", "new-session", "-d", "-s", session])
    env_args = [arg for key, value in env.items() for arg in ("-e", f"{key}={value}")]
    return _run([*opener, "-n", name, "-c", cwd, *env_args, "-P", "-F", "#{window_id}", command])


def type_line(window: str, text: str) -> bool:
    """Type one line into the session's prompt, then submit it with a separate Enter.

    Text first, Enter second: an idle prompt may show a greyed suggestion, and a bare Enter
    would submit it.
    """
    rc, _ = _run(["tmux", "send-keys", "-t", window, "-l", _one_line(text)])
    if rc != 0:
        return False
    _sleep(0.5)  # the prompt must take the paste before the Enter
    rc, _ = _run(["tmux", "send-keys", "-t", window, "Enter"])
    return rc == 0


def press(window: str, key: str) -> bool:
    rc, _ = _run(["tmux", "send-keys", "-t", window, key])
    return rc == 0


def close(window: str) -> bool:
    rc, _ = _run(["tmux", "kill-window", "-t", window])
    return rc == 0


def capture(window: str, lines: int | None = None) -> str | None:
    """What the window shows (with ``lines`` of scrollback when given); ``None`` if tmux cannot say."""
    argv = ["tmux", "capture-pane", "-p", "-t", window] + (["-S", f"-{lines}"] if lines else [])
    rc, text = _run(argv)
    return text if rc == 0 else None
