"""Agent sessions, behind one interface: the agent CLI (``ClaudeCode``) and the terminal its
interactive sessions live in (tmux).

``h cycle`` runs one headless session (``run_headless``; ``headless`` is its command line, which
``--dry-run`` prints), ``h preflight`` asks whether a headless
session will honour the project's allow rules (``headless_trust_warning``), and ``h fleet``
drives interactive workers through :class:`Workers`: ``start``, ``send``, ``interrupt``,
``compact``, ``screen``, ``on_trust_dialog``, ``windows``, ``stop``. The tmux calls behind them are
private to this module. ``Workers`` also answers when a worker last wrote (``last_wrote``),
whether its folder is trusted (``trusted``) and the agent's name (``label``); ``fleet`` never
touches the agent itself.

A second agent tool is a second class with the same members, chosen in ``agent``; a second
terminal is a second ``Workers``. ``fleet``, ``cycle`` and ``preflight`` only call these. The review's sessions are not here: they already run
through the ``[review]`` command templates, which name any CLI.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shlex
import shutil
import time
from pathlib import Path

from core.tools import proc

PROJECTS_DIR = Path.home() / ".claude" / "projects"
#: Claude Code's workspace-trust dialog, as a worker's pane shows it before anything else.
TRUST_DIALOG = re.compile(r"Yes, I trust this folder|Is this a project you created or one you trust")


def _trust_record() -> Path:
    """Where Claude Code keeps per-project trust: ``$CLAUDE_CONFIG_DIR/.claude.json`` or ``~/.claude.json``."""
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home()) / ".claude.json"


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

    def run_headless(self, prompt: str, *, cwd: Path, timeout: float, permission_mode: str,
                     max_turns: int, settings_path: str) -> proc.Run:
        """Run one headless session to the end, its output on the terminal, stdin closed."""
        return proc.run(self.headless(prompt, permission_mode=permission_mode, max_turns=max_turns,
                                      settings_path=settings_path),
                        cwd=cwd, timeout=timeout, input="", capture=False)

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

        Claude Code's rule: a trusted folder covers the folders inside it, so a worker's slot under
        a trusted checkout opens without the dialog. Read from Claude Code's own record
        (:func:`_trust_record`), never written. ``None`` when the record cannot be read.
        Confirmed for interactive sessions; that ``claude -p`` (``h cycle``) follows the same rule
        is assumed, not checked (#48), and ``headless_trust_warning`` is only a warning.
        """
        try:
            projects = json.loads(_trust_record().read_text(encoding="utf-8")).get("projects") or {}
        except (OSError, ValueError, AttributeError):
            return None
        given, here = Path(path).absolute(), Path(path).resolve()
        for folder in (here, *here.parents, given, *given.parents):
            entry = projects.get(str(folder))
            if isinstance(entry, dict) and entry.get("hasTrustDialogAccepted") is True:
                return True
        return False

    def headless_trust_warning(self, root: Path) -> str | None:
        """A warning when ``root`` is not a trusted workspace (:meth:`trusted`): an untrusted one
        drops the project's allow rules in headless runs. ``None`` when trusted, or when ``claude``
        is not installed."""
        if shutil.which("claude") is None or self.trusted(root):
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
    r = proc.run(argv, timeout=600)
    return r.rc, r.out


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _one_line(text: str) -> str:
    return " ".join(str(text).split())


def _windows() -> set[str]:
    """The ids of every tmux window alive."""
    rc, out = _run(["tmux", "list-windows", "-a", "-F", "#{window_id}"])
    return set(out.split()) if rc == 0 else set()


def _open_window(session: str, name: str, cwd, env: dict, command: str) -> tuple[int, str]:
    """A detached window of ``session`` (the session too, if it is not there) running ``command``
    in ``cwd``; the output's last line is the window id."""
    has_session, _ = _run(["tmux", "has-session", "-t", session])
    opener = (["tmux", "new-window", "-d", "-t", f"{session}:"] if has_session == 0
              else ["tmux", "new-session", "-d", "-s", session])
    env_args = [arg for key, value in env.items() for arg in ("-e", f"{key}={value}")]
    return _run([*opener, "-n", name, "-c", cwd, *env_args, "-P", "-F", "#{window_id}", command])


def _type_line(window: str, text: str) -> bool:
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


def _press(window: str, key: str) -> bool:
    rc, _ = _run(["tmux", "send-keys", "-t", window, key])
    return rc == 0


def _close(window: str) -> bool:
    rc, _ = _run(["tmux", "kill-window", "-t", window])
    return rc == 0


def _capture(window: str, lines: int | None = None) -> str | None:
    """What the window shows (with ``lines`` of scrollback when given); ``None`` if tmux cannot say."""
    argv = ["tmux", "capture-pane", "-p", "-t", window] + (["-S", f"-{lines}"] if lines else [])
    rc, text = _run(argv)
    return text if rc == 0 else None


# ── workers: what ``h fleet`` does with an interactive session ──────────────────────────


class StartError(Exception):
    """The terminal could not open a worker's window; the message says why."""


class Workers:
    """Interactive workers of one agent tool, each in its own window of the tmux session
    ``session``. A worker's handle is its window id; the tmux calls and the agent's keys and
    commands (interrupt, compact, the trust dialog) stay in here."""

    def __init__(self, agent: ClaudeCode, session: str):
        self._agent = agent
        self.session = session

    @property
    def label(self) -> str:
        """The agent tool's name, for messages ("Claude Code")."""
        return self._agent.label

    def trusted(self, cwd) -> bool | None:
        """Whether a worker started in ``cwd`` opens without the agent's trust dialog; ``None``
        when the agent's record cannot be read."""
        return self._agent.trusted(Path(cwd))

    def last_wrote(self, cwd) -> datetime.datetime | None:
        """When a worker in ``cwd`` last wrote to its transcript (UTC); ``None`` if it never has."""
        times = [p.stat().st_mtime for p in self._agent.transcripts(cwd) if p.is_file()]
        return datetime.datetime.fromtimestamp(max(times), datetime.UTC) if times else None

    @property
    def attach(self) -> str:
        """The command a human runs to watch the workers."""
        return f"tmux attach -t {self.session}"

    def start(self, name: str, *, root: Path, cwd, env: dict, model: str, effort: str,
              permission_mode: str, system_prompt: str, prompt: str, resume: bool = False) -> str:
        """Start a worker in a detached window running the agent in ``cwd``; its window id.
        ``resume`` continues the slot's last conversation. Raises :class:`StartError`."""
        command = self._agent.interactive(root=root, cwd=cwd, model=model, effort=effort,
                                         permission_mode=permission_mode, system_prompt=system_prompt,
                                         prompt=prompt, resume=resume)
        rc, out = _open_window(self.session, name, cwd, {**env, **self._agent.env}, command)
        if rc != 0:
            raise StartError(f"tmux could not open a window: {out.strip()[-300:]}")
        return out.strip().splitlines()[-1]

    def windows(self) -> set[str]:
        """The ids of the tmux windows open in the session. A worker whose window is gone has stopped;
        an open window says nothing more."""
        return _windows()

    def send(self, window: str, text: str) -> bool:
        """Type one line into the worker's prompt and submit it."""
        return _type_line(window, text)

    def interrupt(self, window: str) -> bool:
        return _press(window, self._agent.interrupt_key)

    def compact(self, window: str) -> bool:
        return _type_line(window, self._agent.compact)

    def screen(self, window: str, lines: int | None = None) -> str | None:
        """What the worker's window shows (with ``lines`` of scrollback); ``None`` if unknown."""
        return _capture(window, lines)

    def on_trust_dialog(self, window: str) -> bool:
        """Whether the worker waits on the agent's trust dialog."""
        screen = _capture(window)
        return screen is not None and self._agent.on_trust_dialog(screen)

    def stop(self, window: str) -> bool:
        return _close(window)
