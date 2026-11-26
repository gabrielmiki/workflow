"""The fleet: several ``/ticket-run`` workers under one lead session (``/fleet``).

    h fleet spawn <ID> [--model M] [--effort E] [--permission-mode P]   a slot + a tmux window
    h fleet watch [--interval S] [--silent-minutes N] [--once]          wait for one event
    h fleet status [--json]                                             what is true now
    h fleet answer <ID> --ref <pause id> --text '<answer>' | --resend    the human's answer
    h fleet tell <ID> --text '<one instruction>'                         relay an instruction
    h fleet compact <ID> [--timeout S] [--continue-only]                 at C1 / C3 only
    h fleet overlap                                                      scope collisions
    h fleet retire <ID> [--force]                                        give the slot back
    h fleet prs                                                          every fleet PR (or branch) not merged
    h fleet reserve-id <ID>                                              a new ticket id for <ID>'s follow-up
    h fleet inspect <ID> [--lines N]                                     a stuck worker
    h fleet interrupt <ID>                                               one Escape (human's word)
    h fleet relaunch <ID> [--fresh] [--force]                            a dead worker, same slot
    h fleet scorecard <ID> [--store PATH]                                minutes, waits, attempts
    h fleet scan <ID> [--store PATH] [--handoff PATH]                    secrets in the signals

How it works:

* A **worker** is one ``claude`` session running ``/ticket-run <ID>`` in its own slot (a
  ``[worktree] tool`` lease, or a plain ``git worktree`` under ``[fleet] slot_dir``, by default
  ``.harness/run/fleet/slots/<ID>`` inside the main checkout: gitignored, and trusted by Claude
  Code because the main checkout is) and its own window of the tmux session ``[fleet] session``.
  Never in the main checkout itself. Workers run ``[fleet] model`` at ``[fleet] effort``
  (Opus 5.5 at medium by default), with prompt suggestions off. The **lead** is the session in the main checkout, with no ticket
  armed; it relays and never writes into a slot.
* The slot's signal store is the event bus. ``watch`` is a plain file loop that spends no
  tokens: run it as a background command and its exit wakes the lead. It exits on one event:
  ``question`` (an open ``human_pause``), ``aborted``, ``review_blocked``, ``review_done``
  (``review_final``), ``normalized`` (the phase moved to ``red``: run ``overlap``),
  ``checkpoint`` (the worker waits at C1 or C3: run ``compact``), ``done`` (the state file),
  ``chore_pr`` (a done worker on its pushed ``chore/…`` branch, nothing left to commit),
  ``trust`` (the window waits on Claude Code's trust dialog, before the first signal: the
  human accepts it), ``dead`` (the window is gone), ``silent`` (nothing written for ``silent_minutes``, repeated
  with a count, never while a question is open, nor while an ``h quiet`` or ``h gate`` run is
  alive in the slot, up to ``gate_ceiling_minutes``) or ``idle`` (no worker left). A record is
  remembered by its id, never by its position: the store is tracked, and a branch switch
  rewrites it.
* **An event is not the current state.** ``status`` re-reads every slot's state and store.
* **An answer is written before it is typed**, to ``.harness/run/fleet/inbox/``, so a lost
  keystroke loses nothing. The worker records the ``resolution`` in its own store: one writer
  per store. A question with an inbox answer is not open any more.
* ``chore_pr`` and ``retire`` count a signals branch as pushed only when its upstream is
  ``origin/<that branch>`` with nothing ahead: a branch cut from ``origin/main`` tracks main.
* ``compact`` types ``/compact`` into a worker that reported a ``checkpoint``, waits for the
  context hook's ``compaction_resumed`` in the slot's store, then types ``FLEET CONTINUE``.
* ``watch`` leaves a heartbeat in ``.harness/run/fleet/watch.json``; a second watcher is
  refused, and ``status`` says when none is running.
* ``prs`` is the one command that reads the forge: one ``gh pr view`` per fleet PR not seen
  merged or closed yet. With ``[review] forge = "none"`` it reads the branches on ``origin``
  instead: merged, fast-forward (with the push the human runs), behind or conflict. The watcher
  makes no network call.
* ``reserve-id`` hands out new ticket ids: a worker sees only its own slot, so two workers
  would both pick "the next free id". The lead scans every checkout and ``origin`` branch.

The registry is ``.harness/run/fleet/fleet.json`` in the lead's checkout (gitignored). Every
command prints JSON (``status`` a table unless ``--json``). Exit codes: 0 done · 1 partly done,
a collision, a PR that needs something, or a scan finding · 2 refused.
"""

from __future__ import annotations

import argparse
import datetime
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import guard
import proc
import scopecheck

PROJECTS_DIR = Path.home() / ".claude" / "projects"
DEFAULTS = {"max_workers": 3, "session": "", "claude": "claude", "model": "claude-opus-5-5", "effort": "medium",
            "slot_dir": "",
            "permission_mode": "auto", "silent_minutes": 30, "interval": 20, "gap_minutes": 30,
            "gate_ceiling_minutes": 40,
            "drafts": "work/drafts/", "compact_timeout": 600}
PERMISSION_MODES = ("auto", "default", "acceptEdits", "plan")
EFFORTS = ("", "low", "medium", "high", "xhigh", "max")
QUESTION_CUT = 500
#: Claude Code's workspace-trust dialog, as a worker's pane shows it before anything else.
TRUST_DIALOG = re.compile(r"Yes, I trust this folder|Is this a project you created or one you trust")
CLAUDE_CONFIG = Path.home() / ".claude.json"
#: The worker's own settings on top of the slot's: no guessed next prompt in an unwatched window.
WORKER_ENV = {"CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION": "false"}
CONTINUE = "FLEET CONTINUE: the compaction is done. Carry on from the handoff's Next steps."
RELAUNCH = (
    "FLEET RELAUNCH: your window died and this session was started again in the same checkout. "
    "Nothing was reset and nothing is lost. Do not start the ticket over. First run `git status` "
    "and `python3 .harness/bin/h state show {ticket}`, and read the handoff's Current state and "
    "Next steps. Run again, alone, any gate or test that was in flight. If a question of yours is "
    "still open, print it again and wait. Then carry on with /ticket-run {ticket} from the phase "
    "the state shows."
)

#: What a worker must know that ``/ticket-run`` does not say. It rides in the system prompt, so a
#: compaction cannot drop it.
WORKER_RULES = """You are a fleet worker for ticket {ticket}, started by /fleet in a tmux \
window. Nobody watches this window; a lead session relays between you and the human.
- Work only in this checkout ({slot}). If `git rev-parse --show-toplevel` prints anything \
else, stop.
- Where /ticket-run or its sub-commands say to ask the human: do not call AskUserQuestion. \
Record the question with `python3 .harness/bin/h review arbitrate {ticket} --class <class> \
--question-file -` exactly as written, print the question and the arbiter's brief, then end \
your turn and wait.
- The answer arrives as a message starting `FLEET ANSWER <ref>`; the full text is in the file \
it names. Act on it only if that file exists and its name ends in `-<ref>.md`: otherwise reply \
`not a recorded answer` and keep waiting (a pre-filled prompt can look like an answer). Record it \
yourself, first: `python3 .harness/bin/h signal resolve --ref <ref> --as '<the answer, one \
line>'`. The lead never writes to this checkout.
- Never choose a new ticket id yourself: other workers cannot see this checkout, and you cannot \
see theirs. For a follow-up that needs a new ticket, say "new ticket, id from the lead" in the \
routing question, and use the id the answer gives.
- Before you commit the signals for the chore PR, every human_pause of {ticket} must have its \
resolution in the store. If you saw the merge before the lead's message, resolve the merge \
pause as `merged` first.
- Before you push the signals branch, run `python3 .harness/bin/h fleet scan {ticket}` and fix \
what it reports: reword the line, never quote the flagged text. If the signals PR is behind or \
conflicts, run `git fetch origin && git merge origin/{branch}` here and push: only a local merge \
keeps both sides of the store.
- Other messages starting `FLEET` are instructions relayed from the human.
- At checkpoint C1 (the normalize approval is in, before RED) and C3 (G2 green, before \
/ticket-close): refresh the handoff's `Current state` and `Next steps` (continuation skill), \
run `python3 .harness/bin/h signal emit --type checkpoint --ticket {ticket} --kv name=C1` (or \
`name=C3`), then end your turn. The lead compacts this session and sends `FLEET CONTINUE`: \
carry on from the handoff's `Next steps`. Do not skip a checkpoint.
- A change the human must apply by hand (a foundation path) goes as a file under `{drafts}` \
in this checkout: never commit it, and name it in the merge question. The lead carries it to \
the main checkout when it retires you. Nothing else goes there: evidence goes in the handoff's \
`evidence/{ticket}/` folder, and with no forge the PR body is the handoff's `## PR body` section.
- Never merge. After the merge pause, wait for the lead's message."""


class FleetError(RuntimeError):
    """A refused command. Exit 2."""


# ── small helpers (tmux, time, files) ─────────────────────────────────────────────────


def _run(argv, cwd=None) -> tuple[int, str]:
    try:
        res = subprocess.run([str(a) for a in argv], cwd=cwd, capture_output=True, text=True,  # noqa: S603
                             timeout=600, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)
    return res.returncode, (res.stdout or "") + (res.stderr or "")


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _when(stamp: str) -> datetime.datetime:
    moment = datetime.datetime.fromisoformat(stamp)
    return moment if moment.tzinfo else moment.replace(tzinfo=datetime.UTC)


def _minutes(start: datetime.datetime, end: datetime.datetime) -> int:
    return int((end - start).total_seconds() // 60)


def _one_line(text: str) -> str:
    return " ".join(str(text).split())


def settings(cfg) -> dict:
    raw = {**DEFAULTS, **(cfg.raw.get("fleet") or {})}
    if not raw["session"]:
        raw["session"] = re.sub(r"[^A-Za-z0-9_-]", "-", cfg.name) + "-fleet"
    if raw["permission_mode"] not in PERMISSION_MODES:
        raise FleetError(f"fleet.permission_mode must be one of {PERMISSION_MODES} (bypassPermissions is never "
                         "offered: the deny list and the guard must apply in every slot)")
    if raw["effort"] not in EFFORTS:
        raise FleetError(f"fleet.effort must be one of {EFFORTS[1:]} or empty")
    for key in ("max_workers", "silent_minutes", "interval", "gap_minutes", "compact_timeout",
                "gate_ceiling_minutes"):
        if not isinstance(raw[key], int) or isinstance(raw[key], bool) or raw[key] < 1:
            raise FleetError(f"fleet.{key} must be a positive integer")
    if not isinstance(raw["slot_dir"], str):
        raise FleetError("fleet.slot_dir must be a folder path (empty = .harness/run/fleet/slots)")
    if not str(raw["drafts"]).endswith("/"):
        raw["drafts"] = str(raw["drafts"]) + "/"
    return raw


def fleet_dir(cfg) -> Path:
    return cfg.run_dir / "fleet"


def slot_parent(cfg) -> Path:
    """Where ``git worktree`` slots go: inside the main checkout unless ``[fleet] slot_dir`` says."""
    configured = settings(cfg)["slot_dir"]
    if not configured:
        return fleet_dir(cfg) / "slots"
    path = Path(configured).expanduser()
    return path if path.is_absolute() else cfg.root / path


def trusted(path: Path) -> bool | None:
    """Has Claude Code's trust dialog been accepted for ``path`` or a folder above it?

    Read from Claude Code's own record, never written. ``None`` when the record cannot be read.
    """
    try:
        projects = json.loads(CLAUDE_CONFIG.read_text(encoding="utf-8")).get("projects") or {}
    except (OSError, json.JSONDecodeError, AttributeError):
        return None
    here = path.resolve()
    for folder in (here, *here.parents):
        if (projects.get(str(folder)) or {}).get("hasTrustDialogAccepted"):
            return True
    return False


def load(cfg) -> dict:
    path = fleet_dir(cfg) / "fleet.json"
    if not path.is_file():
        return {"workers": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def _save(cfg, registry: dict) -> None:
    fleet_dir(cfg).mkdir(parents=True, exist_ok=True)
    tmp = fleet_dir(cfg) / "fleet.json.tmp"
    tmp.write_text(json.dumps(registry, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(fleet_dir(cfg) / "fleet.json")


def _worker(registry: dict, ticket: str) -> dict:
    worker = registry["workers"].get(ticket)
    if worker is None or worker["state"] == "retired":
        raise FleetError(f"{ticket} is not in the fleet")
    return worker


def _store_rel(cfg) -> Path:
    return cfg.signals_store.relative_to(cfg.root)


def _slot_store(cfg, worker: dict) -> Path:
    return Path(worker["slot"]) / _store_rel(cfg)


def _records(store: Path) -> list[dict]:
    if not store.is_file():
        return []
    out = []
    for line in store.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and "type" in record:
            out.append(record)
    return out


def _answered(cfg, ticket: str) -> set:
    """Refs the lead has an inbox answer for. The worker's ``resolution`` may come later."""
    return {p.stem.removeprefix(f"{ticket}-") for p in (fleet_dir(cfg) / "inbox").glob(f"{ticket}-*.md")}


def _resolved(cfg, records: list[dict], ticket: str) -> set:
    return {(r.get("detail") or {}).get("ref") for r in records if r["type"] == "resolution"} | _answered(cfg, ticket)


def _arbiter(detail: dict) -> dict:
    """What the arbiter said on a pause, in the fields the lead relays. Never silent."""
    answer = detail.get("arbiter")
    if isinstance(answer, dict):
        return {"status": "answered", **{k: answer.get(k) for k in ("decision", "confidence", "option",
                                                                    "recommendation")}}
    return {"status": detail.get("arbiter_status") or "not_recorded", "reason": detail.get("arbiter_reason")}


def _arbiter_line(arbiter: dict) -> str:
    if arbiter["status"] != "answered":
        why = f": {_one_line(arbiter['reason'])[:120]}" if arbiter.get("reason") else ""
        return f"arbiter: none ({arbiter['status']}{why})"
    pick = _one_line(arbiter.get("recommendation") or arbiter.get("option") or "?")[:160]
    return f"arbiter: {arbiter['decision']}, confidence {arbiter['confidence']}, picks {pick}"


def _open_question(cfg, records: list[dict], ticket: str) -> dict | None:
    """The newest ``human_pause`` of the ticket with no ``resolution`` and no inbox answer."""
    resolved = _resolved(cfg, records, ticket)
    for record in reversed(records):
        if record["type"] == "human_pause" and record.get("ticket") == ticket and record.get("id") not in resolved:
            return record
    return None


def _state(worker: dict) -> dict | None:
    path = Path(worker["slot"]) / ".harness" / "run" / "state" / f"{worker['ticket']}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _activity(cfg, worker: dict) -> datetime.datetime:
    """When the worker last wrote a signal or a transcript line."""
    slot = Path(worker["slot"])
    paths = [_slot_store(cfg, worker)]
    paths += (PROJECTS_DIR / re.sub(r"[^A-Za-z0-9]", "-", str(slot))).glob("*.jsonl")
    times = [p.stat().st_mtime for p in paths if p.is_file()]
    spawned = _when(worker["spawned_at"])
    if not times:
        return spawned
    return max(datetime.datetime.fromtimestamp(max(times), datetime.UTC), spawned)


def _running_gate(worker: dict) -> dict | None:
    """The oldest ``h quiet`` or ``h gate`` run still alive in the slot: ``{name, minutes}``.

    A worker inside a long gate in a background shell shows an idle prompt and writes no
    transcript line: without this it reads as silent.
    """
    found = None
    for marker in sorted((Path(worker["slot"]) / ".harness" / "run" / "running").glob("*.json")):
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
            started, pid, name = _when(data["started"]), int(data["pid"]), str(data["name"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not _pid_alive(pid):
            continue  # a killed run leaves its marker behind
        if found is None or started < found[0]:
            found = (started, name)
    return None if found is None else {"name": found[1], "minutes": _minutes(found[0], _now())}


def _windows() -> set[str]:
    rc, out = _run(["tmux", "list-windows", "-a", "-F", "#{window_id}"])
    return set(out.split()) if rc == 0 else set()


def _type(window: str, text: str) -> bool:
    """Type one line into the worker's prompt, then submit it with a separate Enter.

    Text first, Enter second: an idle prompt may show a greyed suggestion, and a bare Enter
    would submit it.
    """
    rc, _ = _run(["tmux", "send-keys", "-t", window, "-l", _one_line(text)])
    if rc != 0:
        return False
    _sleep(0.5)  # the prompt must take the paste before the Enter
    rc, _ = _run(["tmux", "send-keys", "-t", window, "Enter"])
    return rc == 0


# ── slots ────────────────────────────────────────────────────────────────────────────


def _is_main_checkout(path: Path) -> bool:
    """A main checkout has a ``.git`` directory; a worktree has a ``.git`` file."""
    return (path / ".git").is_dir()


def _tool(cfg) -> str:
    tool = (cfg.raw.get("worktree") or {}).get("tool") or "git"
    return tool if tool == "git" or shutil.which(tool) else "git"


def _lease(cfg, ticket: str) -> tuple[Path, str | None]:
    """A fresh slot for ``ticket``: ``(path, lease id)``. Refuses the main checkout."""
    if _tool(cfg) == "treehouse":
        rc, out = _run(["treehouse", "get", "--lease", "--lease-holder", f"fleet-{ticket}", "--json"], cwd=cfg.root)
        lease = next((json.loads(line) for line in reversed(out.splitlines()) if line.startswith("{")), None)
        if rc != 0 or not lease:
            hint = ""
            if "failed to seed" in out or "quarantin" in out:
                hint = (" — a slot held leftover ignored files, so treehouse could not seed it and quarantined "
                        "it (`treehouse status` names it). Clearing it is the human's call; spawn again takes "
                        "the next free slot")
            raise FleetError(f"treehouse get failed: {out.strip()[-300:]}{hint}")
        slot, lease_id = Path(lease["path"]), lease.get("lease_id")
    else:
        slot, lease_id = slot_parent(cfg) / ticket, None
        slot.parent.mkdir(parents=True, exist_ok=True)
        if slot.exists():
            raise FleetError(f"{slot} already exists: retire the earlier worker or remove it by hand")
        branch = (cfg.raw.get("project") or {}).get("default_branch", "main")
        proc.git(cfg.root, "fetch", "--quiet", "origin", branch)  # best effort: offline still works
        rc, out = proc.git(cfg.root, "worktree", "add", "--detach", str(slot), scopecheck.default_base(cfg))
        if rc != 0:
            raise FleetError(f"git worktree add failed: {out.strip()[-300:]}")
    if slot.resolve() == cfg.root.resolve() or _is_main_checkout(slot):
        _give_back(cfg, slot, lease_id)
        raise FleetError(f"{slot} is a main checkout: a worker never runs there")
    return slot, lease_id


def _give_back(cfg, slot: Path, lease_id: str | None) -> tuple[int, str]:
    if lease_id is not None:
        return _run(["treehouse", "return", "--if-lease-id", lease_id, slot], cwd=cfg.root)
    rc, out = proc.git(cfg.root, "worktree", "remove", str(slot))
    proc.git(cfg.root, "worktree", "prune")
    return rc, out


def _furnish(cfg, slot: Path) -> list[str]:
    """``[worktree] include`` files, then ``isolate`` (must pass), then ``prepare`` (warnings)."""
    wt = cfg.raw.get("worktree") or {}
    slots = slot_parent(cfg).resolve()
    for pattern in wt.get("include", []):
        for source in cfg.root.glob(pattern):
            if source.resolve().is_relative_to(slots):
                continue  # another slot's copy, not the main checkout's file
            dest = slot / source.relative_to(cfg.root)
            if source.is_file() and not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
    if wt.get("isolate"):
        rc, out = proc.sh(wt["isolate"], slot, timeout=600)
        if rc != 0:
            raise FleetError(f"[worktree] isolate failed in {slot} (rc={rc}): the worker would share the main "
                             f"checkout's test resources. {out.strip()[-200:]}")
    warnings = []
    for command in wt.get("prepare", []):
        rc, out = proc.sh(command, slot, timeout=600)
        if rc != 0:
            warnings.append(f"[worktree] prepare `{command}` failed in {slot} (rc={rc}): {out.strip()[-200:]}")
    return warnings


def _claude(cfg, conf: dict, ticket: str, slot, model: str, effort: str, permission_mode: str, tail: list) -> str:
    """The worker's command line: the same model, effort, mode and rules at spawn and relaunch."""
    branch = (cfg.raw.get("project") or {}).get("default_branch", "main")
    rules = WORKER_RULES.format(ticket=ticket, slot=slot, branch=branch, drafts=conf["drafts"])
    head = shlex.split(conf["claude"])  # an executable, or a command with its own arguments
    if model:
        head += ["--model", model]
    if effort:
        head += ["--effort", effort]
    head += ["--permission-mode", permission_mode]
    head += ["--settings", json.dumps(_worker_settings(cfg, slot), sort_keys=True)]
    return shlex.join([*head, "--append-system-prompt", rules, *tail])


def _worker_settings(cfg, slot) -> dict:
    """Added to the slot's own settings: no prompt suggestions, and, for a slot inside the main
    checkout, the main checkout's own ``CLAUDE.md`` excluded. Claude Code 2.1.332 already stops
    at the slot's worktree root (checked with ``/context``); the exclusion keeps it so if a
    version reads the folders above it, since the main checkout may be on an older commit."""
    extra: dict = {"promptSuggestionEnabled": False}
    root = cfg.root.resolve()
    if Path(slot).resolve().is_relative_to(root):
        extra["claudeMdExcludes"] = [str(root / "CLAUDE.md"), str(root / "CLAUDE.local.md"),
                                     str(root / ".claude" / "CLAUDE.md")]
    return extra


def _open_window(conf: dict, ticket: str, slot, command: str) -> tuple[int, str]:
    has_session, _ = _run(["tmux", "has-session", "-t", conf["session"]])
    opener = (["tmux", "new-window", "-d", "-t", f"{conf['session']}:"] if has_session == 0
              else ["tmux", "new-session", "-d", "-s", conf["session"]])
    env = [arg for key, value in {"HARNESS_FLEET_TICKET": ticket, **WORKER_ENV}.items()
           for arg in ("-e", f"{key}={value}")]
    return _run([*opener, "-n", ticket, "-c", slot, *env, "-P", "-F", "#{window_id}", command])


def spawn(cfg, ticket: str, model: str | None = None, effort: str | None = None,
          permission_mode: str | None = None) -> dict:
    import state as state_mod

    conf = settings(cfg)
    if not cfg.is_ticket(ticket):
        raise FleetError(f"{ticket!r} does not match project.ticket_pattern")
    if not _is_main_checkout(cfg.root):
        raise FleetError("run the lead from the main checkout, not from a worktree")
    armed = state_mod.active_ticket(cfg)
    if armed:
        raise FleetError(f"{armed} is armed in this checkout: the lead runs with no ticket armed")
    permission_mode = permission_mode or conf["permission_mode"]
    if permission_mode not in PERMISSION_MODES:
        raise FleetError(f"--permission-mode must be one of {PERMISSION_MODES}")
    registry = load(cfg)
    known = registry["workers"].get(ticket)
    if known is not None and known["state"] != "retired":
        raise FleetError(f"{ticket} is already in the fleet (slot {known['slot']}); a dead or silent worker is "
                         "relaunched, never spawned again")
    live = [w for w in registry["workers"].values() if w["state"] != "retired"]
    if len(live) >= conf["max_workers"]:
        raise FleetError(f"{len(live)} workers already ([fleet] max_workers = {conf['max_workers']}): queue "
                         "the ticket, or ask the human to raise the limit")

    slot, lease_id = _lease(cfg, ticket)
    try:
        warnings = _furnish(cfg, slot)
    except FleetError:
        _give_back(cfg, slot, lease_id)
        raise
    if trusted(slot) is False:
        warnings.append(f"{slot} is not under a folder Claude Code trusts: the window will open on the trust "
                        "dialog (a `trust` event); the human accepts it with "
                        f"`tmux attach -t {conf['session']}`")
    model = conf["model"] if model is None else model
    effort = conf["effort"] if effort is None else effort
    command = _claude(cfg, conf, ticket, slot, model, effort, permission_mode, [f"/ticket-run {ticket}"])
    rc, out = _open_window(conf, ticket, slot, command)
    if rc != 0:
        _give_back(cfg, slot, lease_id)
        raise FleetError(f"tmux could not open a window: {out.strip()[-300:]}")
    worker = {
        "ticket": ticket, "slot": str(slot), "lease_id": lease_id, "window": out.strip().splitlines()[-1],
        "model": model, "effort": effort, "permission_mode": permission_mode,
        "spawned_at": _now().isoformat(timespec="seconds"),
        # What an earlier run of this ticket left in the slot's store is not news.
        "seen": [r["id"] for r in _records(slot / _store_rel(cfg)) if r.get("ticket") == ticket and "id" in r],
        "state": "active", "silent_at": None, "silent_count": 0,
    }
    registry["workers"][ticket] = worker
    _save(cfg, registry)
    return {**worker, "warnings": warnings, "attach": f"tmux attach -t {conf['session']}"}


# ── watch ────────────────────────────────────────────────────────────────────────────


def _event_of(record: dict) -> str | None:
    kind, detail = record["type"], record.get("detail") or {}
    if kind == "human_pause":
        return "question"
    if kind == "abort":
        return "aborted"
    if kind == "review_final":
        return "review_done"
    if kind == "review_verdict" and detail.get("outcome") == "blocked":
        return "review_blocked"
    if kind == "phase" and detail.get("to") == "red":
        return "normalized"
    if kind == "checkpoint":
        return "checkpoint"
    return None


def _next_signal(cfg, worker: dict) -> dict | None:
    """The first waking record of the ticket not reported yet, in file order, by id."""
    records = _records(_slot_store(cfg, worker))
    seen = set(worker.setdefault("seen", []))
    resolved = _resolved(cfg, records, worker["ticket"])
    for record in records:
        ident = record.get("id")
        if ident is None or ident in seen or record.get("ticket") != worker["ticket"]:
            continue
        event = _event_of(record)
        if event is None:
            continue
        worker["seen"].append(ident)
        seen.add(ident)
        # The lead runs `status` on every wake and may have answered this one already.
        if event == "question" and ident in resolved:
            continue
        detail = record.get("detail") or {}
        if event in ("review_done", "review_blocked") and detail.get("pr"):
            worker["pr"] = detail["pr"]
        if event == "review_done":
            rc, out = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=worker["slot"])
            if rc == 0 and out.strip() not in ("", "HEAD"):
                worker["branch"] = out.strip()  # what `prs` follows when there is no forge
        found = {"event": event, "ref": ident, "at": record.get("at"), "detail": detail}
        if event == "question":
            found["arbiter"] = _arbiter(detail)  # advice for the human, never the answer
        return found
    return None


def _trust_prompt(cfg, worker: dict) -> dict | None:
    """The window waits on the trust dialog. Looked for only before the worker's first signal."""
    if worker.get("trust_reported") or any(r.get("ticket") == worker["ticket"]
                                           for r in _records(_slot_store(cfg, worker))):
        return None
    rc, pane = _run(["tmux", "capture-pane", "-p", "-t", worker["window"]])
    if rc != 0 or not TRUST_DIALOG.search(pane):
        return None
    worker["trust_reported"] = True
    return {"event": "trust", "detail": {"window": worker["window"], "slot": worker["slot"]}}


def _drafts(cfg, slot: Path) -> list[str]:
    root = slot / settings(cfg)["drafts"]
    if not root.is_dir():
        return []
    return sorted(p.relative_to(slot).as_posix() for p in root.rglob("*") if p.is_file() or p.is_symlink())


def _branch_line(line: str) -> tuple[str, bool]:
    """``(branch, pushed)`` from the first line of ``git status --porcelain --branch``.

    Pushed means the upstream is ``origin/<this branch>`` with nothing ahead. An upstream alone
    proves nothing: a branch cut with ``git switch -c chore/… origin/main`` tracks
    ``origin/main`` and was never pushed.
    """
    head = line.removeprefix("## ")
    branch, sep, rest = head.partition("...")
    if not sep:
        return branch.split(" ", 1)[0], False
    upstream, _, where = rest.partition(" ")
    return branch, upstream == f"origin/{branch}" and "ahead" not in where and "gone" not in where


def _chore_pr(cfg, worker: dict) -> dict | None:
    """A done worker on its pushed ``chore/…`` branch with nothing left to commit. Read from git."""
    if worker.get("chore_reported"):
        return None
    rc, out = _run(["git", "status", "--porcelain", "--branch", "--untracked-files=all"], cwd=worker["slot"])
    lines = out.splitlines()
    if rc != 0 or not lines or len(lines) > 1:
        return None  # something left uncommitted
    branch, pushed = _branch_line(lines[0])
    if not pushed or not branch.startswith("chore/"):
        return None
    worker["chore_reported"], worker["chore_branch"] = True, branch
    state = _state(worker) or {}
    places = scan_places(cfg, worker["ticket"], _slot_store(cfg, worker),
                         Path(worker["slot"]) / state["handoff"] if state.get("handoff") else None)
    detail = {"branch": branch, "scan": "failed" if places else "ok"}
    if places:
        detail["scan_findings"] = places
    drafts = _drafts(cfg, Path(worker["slot"]))
    if drafts:
        detail["drafts"] = drafts
    return {"event": "chore_pr", "detail": detail}


def watch_pass(cfg, registry: dict, silent_minutes: int) -> dict | None:
    """One look at every live worker. Returns the first event, with the registry updated."""
    windows = None
    for ticket in sorted(registry["workers"]):
        worker = registry["workers"][ticket]
        if worker["state"] != "active":
            continue
        found = _next_signal(cfg, worker)
        if found is not None and found["event"] == "aborted":
            worker["status_reported"] = "aborted"
        if found is None:
            # `done` has no signal of its own, and an abort may be set without one.
            current = (_state(worker) or {}).get("status")
            if current in ("done", "aborted") and worker.get("status_reported") != current:
                worker["status_reported"] = current
                found = {"event": current, "detail": {"status": current}}
        if found is None and worker.get("status_reported") == "done":
            found = _chore_pr(cfg, worker)
        if found is None:
            found = _trust_prompt(cfg, worker)
        if found is None:
            windows = _windows() if windows is None else windows
            if worker["window"] not in windows:
                worker["state"] = "dead"
                found = {"event": "dead", "detail": {"window": worker["window"]}}
        if found is None:
            activity = _activity(cfg, worker)
            quiet = _minutes(activity, _now())
            stamp = activity.isoformat()
            waiting = _open_question(cfg, _records(_slot_store(cfg, worker)), ticket)
            if worker.get("silent_at") != stamp:
                worker["silent_at"], worker["silent_count"] = stamp, 0
            # Reported again every `silent_minutes` while nothing moves: once is a long gate,
            # twice is a wedge (the playbook in /fleet).
            count = worker.get("silent_count", 0)
            # A gate still running is not silence, up to the ceiling: past it, it is reported
            # with the gate named.
            gate = _running_gate(worker)
            in_gate = gate is not None and gate["minutes"] < settings(cfg)["gate_ceiling_minutes"]
            if quiet >= silent_minutes * (count + 1) and not waiting and not in_gate:
                worker["silent_count"] = count + 1
                detail = {"minutes": quiet, "repeat": count + 1}
                if gate is not None:
                    detail["gate"] = gate
                found = {"event": "silent", "detail": detail}
        if found is not None:
            return {"ticket": ticket, "slot": worker["slot"], **found,
                    "next": "h fleet status: an event is not the current state"}
    return None


def _heartbeat(cfg) -> dict | None:
    path = fleet_dir(cfg) / "watch.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    except json.JSONDecodeError:
        return None


def _beat(cfg, stopped_on: str | None) -> None:
    fleet_dir(cfg).mkdir(parents=True, exist_ok=True)
    tmp = fleet_dir(cfg) / "watch.json.tmp"
    tmp.write_text(json.dumps({"pid": os.getpid(), "at": _now().isoformat(timespec="seconds"),
                               "stopped_on": stopped_on}) + "\n", encoding="utf-8")
    tmp.replace(fleet_dir(cfg) / "watch.json")


def _watcher(cfg) -> dict:
    beat = _heartbeat(cfg)
    if beat is None:
        return {"running": False, "stopped_on": None, "minutes_ago": None}
    running = beat.get("stopped_on") is None and _pid_alive(beat.get("pid", -1))
    return {"running": running, "stopped_on": None if running else (beat.get("stopped_on") or "died"),
            "minutes_ago": _minutes(_when(beat["at"]), _now())}


def watch(cfg, interval: int, silent_minutes: int, once: bool) -> dict:
    beat = _heartbeat(cfg)
    if beat and beat.get("stopped_on") is None and beat.get("pid") != os.getpid() and _pid_alive(beat.get("pid", -1)):
        raise FleetError(f"a watcher is already running (pid {beat['pid']}): two would take each other's events")
    while True:
        registry = load(cfg)
        states = [w["state"] for w in registry["workers"].values()]
        if not any(s != "retired" for s in states):
            _beat(cfg, "idle")
            return {"event": "idle", "next": "h fleet prs: a retired worker's signals PR may still need something"}
        event = watch_pass(cfg, registry, silent_minutes)
        _save(cfg, registry)
        if event is not None:
            _beat(cfg, event["event"])
            return event
        if once:
            _beat(cfg, "once")
            return {"event": None}
        if "active" not in states:
            _beat(cfg, "idle")
            return {"event": "idle", "next": "no active worker: handle the dead ones (h fleet status)"}
        _beat(cfg, None)
        _sleep(interval)


# ── status, answer, tell ─────────────────────────────────────────────────────────────


def status(cfg) -> dict:
    windows = _windows()
    rows = []
    for ticket, worker in sorted(load(cfg)["workers"].items()):
        if worker["state"] == "retired":
            continue
        state = _state(worker) or {}
        question = _open_question(cfg, _records(_slot_store(cfg, worker)), ticket)
        row = {"ticket": ticket, "worker": worker["state"], "window_alive": worker["window"] in windows,
               "status": state.get("status"), "phase": state.get("phase"),
               "quiet_minutes": _minutes(_activity(cfg, worker), _now()),
               "pr": worker.get("pr"), "chore_branch": worker.get("chore_branch")}
        if question:
            detail = question.get("detail") or {}
            row["open_question"] = {"ref": question["id"], "class": detail.get("class"),
                                    "question": _one_line(detail.get("question", ""))[:QUESTION_CUT],
                                    "arbiter": _arbiter(detail)}
        rows.append(row)
    return {"workers": rows, "watcher": _watcher(cfg)}


def _table(report: dict) -> str:
    lines = []
    for row in report["workers"]:
        alive = "" if row["window_alive"] or row["worker"] != "active" else " (window gone)"
        lines.append(f"{row['ticket']}: {row['worker']}{alive} · {row['status'] or 'not armed'} · "
                     f"{row['phase'] or '-'} · quiet {row['quiet_minutes']} min"
                     + (f" · PR #{row['pr']}" if row.get("pr") else "")
                     + (f" · {row['chore_branch']}" if row.get("chore_branch") else ""))
        question = row.get("open_question")
        if question:
            lines.append(f"  question {question['ref']} ({question['class']}): {question['question']}")
            lines.append(f"  {_arbiter_line(question['arbiter'])}")
    if not report["workers"]:
        lines.append("no worker in the fleet")
    watcher = report["watcher"]
    if watcher["running"]:
        lines.append("watcher: running")
    elif report["workers"]:
        lines.append(f"NO WATCHER is running (last stop: {watcher['stopped_on'] or 'never started'}): handle what "
                     "is above, then start `h fleet watch` in the background")
    return "\n".join(lines)


def answer(cfg, ticket: str, ref: str, text: str | None, resend: bool) -> dict:
    registry = load(cfg)
    worker = _worker(registry, ticket)
    inbox = fleet_dir(cfg) / "inbox" / f"{ticket}-{ref}.md"
    if resend:
        if not inbox.is_file():
            raise FleetError(f"no recorded answer for {ticket} {ref}")
        text = inbox.read_text(encoding="utf-8").split("\n\n", 1)[1].strip()
    else:
        if not (text or "").strip():
            raise FleetError("give the answer with --text")
        if inbox.is_file():
            raise FleetError(f"{ref} already has an answer in {inbox}: use --resend")
        question = _open_question(cfg, _records(_slot_store(cfg, worker)), ticket)
        if question is None or question.get("id") != ref:
            raise FleetError(f"{ref} is not {ticket}'s open question")
        # The durable record first. Only the worker writes to its own store.
        inbox.parent.mkdir(parents=True, exist_ok=True)
        inbox.write_text(f"# Answer to {ref} ({ticket}), {_now().isoformat(timespec='seconds')}\n\n{text.strip()}\n",
                         encoding="utf-8")
    delivered = _type(worker["window"], f"FLEET ANSWER {ref}: {_one_line(text)} (full text: {inbox})")
    out = {"ticket": ticket, "ref": ref, "inbox": str(inbox), "delivered": delivered}
    if not delivered:
        out["next"] = f"the answer is recorded; check `h fleet status`, then `h fleet answer {ticket} --ref {ref} --resend`"
    return out


def tell(cfg, ticket: str, text: str) -> dict:
    if not text.strip():
        raise FleetError("give the instruction with --text")
    worker = _worker(load(cfg), ticket)
    return {"ticket": ticket, "delivered": _type(worker["window"], f"FLEET {text}")}


# ── a stuck worker: inspect, interrupt, relaunch ─────────────────────────────────────


def inspect(cfg, ticket: str, lines: int) -> dict:
    """What is true now about one worker. Reads only: a dead window is not lost work."""
    worker = _worker(load(cfg), ticket)
    slot = Path(worker["slot"])
    state = _state(worker) or {}
    records = _records(_slot_store(cfg, worker))
    mine = [r for r in records if r.get("ticket") == ticket]
    question = _open_question(cfg, records, ticket)
    history = state.get("phase_history") or []
    alive = worker["window"] in _windows()
    rc, out = _run(["git", "status", "--porcelain", "--branch"], cwd=slot)
    porcelain = out.splitlines() if rc == 0 else []
    rc_ahead, ahead = _run(["git", "log", "--oneline", "@{upstream}..HEAD"], cwd=slot)
    pane = None
    if alive:
        rc_pane, text = _run(["tmux", "capture-pane", "-p", "-t", worker["window"], "-S", f"-{lines}"])
        pane = "\n".join(text.rstrip().splitlines()[-lines:]) if rc_pane == 0 else None
    since = history[-1].get("at") if history else None
    return {
        "ticket": ticket, "slot": str(slot), "slot_exists": slot.is_dir(), "window_alive": alive,
        "registry_state": worker["state"], "relaunches": worker.get("relaunches", 0),
        "status": state.get("status"), "phase": state.get("phase"),
        "minutes_in_phase": _minutes(_when(since), _now()) if since else None,
        "quiet_minutes": _minutes(_activity(cfg, worker), _now()),
        # An `h quiet` or `h gate` run alive in the slot: the worker is in a gate, whatever the pane shows.
        "running_gate": _running_gate(worker),
        "open_question": question.get("id") if question else None,
        "last_signals": [{"type": r["type"], "at": r.get("at")} for r in mine[-5:]],
        "git": {"branch": porcelain[0].removeprefix("## ") if porcelain else None,
                "uncommitted": max(len(porcelain) - 1, 0),
                # None: the branch has no upstream yet, so nothing of it is pushed.
                "unpushed_commits": len(ahead.splitlines()) if rc_ahead == 0 else None},
        "pane": pane,
    }


def interrupt(cfg, ticket: str) -> dict:
    worker = _worker(load(cfg), ticket)
    rc, _ = _run(["tmux", "send-keys", "-t", worker["window"], "Escape"])
    return {"ticket": ticket, "delivered": rc == 0}


def relaunch(cfg, ticket: str, fresh: bool, force: bool = False) -> dict:
    """Start a dead worker again in the slot it already has. Never a second slot."""
    conf = settings(cfg)
    registry = load(cfg)
    worker = _worker(registry, ticket)
    if worker["window"] in _windows():
        raise FleetError(f"{ticket}'s window is alive: a live agent still owns the slot. Use `tell`, or "
                         "`interrupt` first; relaunch is for a dead window only")
    current = (_state(worker) or {}).get("status")
    if current in ("done", "aborted"):
        raise FleetError(f"{ticket} is {current}: there is nothing to resume")
    slot = Path(worker["slot"])
    if not slot.is_dir():
        raise FleetError(f"{slot} is gone: report the ticket blocked, do not spawn it again")
    if worker.get("relaunches", 0) >= 1 and not force:
        raise FleetError(f"{ticket} died after a relaunch already: report it to the human as blocked, with both "
                         "phases. Another start only on the human's word: h fleet relaunch --force")
    message = RELAUNCH.format(ticket=ticket)
    tail = [message] if fresh else ["--continue", message]
    command = _claude(cfg, conf, ticket, slot, worker.get("model", ""), worker.get("effort", ""),
                      worker.get("permission_mode", conf["permission_mode"]), tail)
    rc, out = _open_window(conf, ticket, slot, command)
    if rc != 0:
        raise FleetError(f"tmux could not open a window: {out.strip()[-300:]}")
    worker.update(window=out.strip().splitlines()[-1], state="active", relaunches=worker.get("relaunches", 0) + 1,
                  silent_at=None, silent_count=0)
    _save(cfg, registry)
    return {"ticket": ticket, "slot": str(slot), "window": worker["window"], "relaunches": worker["relaunches"],
            "resumed": not fresh}


# ── compact ──────────────────────────────────────────────────────────────────────────


def _waiting_checkpoint(records: list[dict], ticket: str) -> tuple[dict | None, bool]:
    """The ticket's newest ``checkpoint``, and whether a compaction ended after it."""
    for index in range(len(records) - 1, -1, -1):
        record = records[index]
        if record["type"] == "checkpoint" and record.get("ticket") == ticket:
            later = records[index + 1:]
            return record, any(r["type"] == "compaction_resumed" and r.get("ticket") == ticket for r in later)
    return None, False


def compact(cfg, ticket: str, timeout: int, interval: int, continue_only: bool) -> tuple[int, dict]:
    worker = _worker(load(cfg), ticket)
    store = _slot_store(cfg, worker)
    checkpoint, resumed = _waiting_checkpoint(_records(store), ticket)
    if checkpoint is None or (resumed and not continue_only):
        raise FleetError(f"{ticket} is not waiting at a checkpoint: compact only after its `checkpoint` event")
    name = (checkpoint.get("detail") or {}).get("name")
    if not continue_only:
        if not _type(worker["window"], "/compact"):
            return 1, {"ticket": ticket, "checkpoint": name, "compacted": False, "continued": False}
        waited = 0
        while not resumed and waited < timeout:
            _sleep(interval)
            waited += interval
            _, resumed = _waiting_checkpoint(_records(store), ticket)
    if not resumed:
        return 1, {"ticket": ticket, "checkpoint": name, "compacted": False, "continued": False,
                   "next": f"no compaction_resumed signal in {store}: look at the window, then "
                           f"`h fleet compact {ticket} --continue-only` once it is recorded"}
    continued = _type(worker["window"], CONTINUE)
    return (0 if continued else 1), {"ticket": ticket, "checkpoint": name, "compacted": True, "continued": continued}


# ── overlap ──────────────────────────────────────────────────────────────────────────

_WILD = re.compile(r"[*?\[]")


def globs_collide(first: str, second: str) -> bool:
    """Whether one file can be in both scopes. Over-reports two wildcards under one folder on
    purpose: a false alarm costs one look, a missed overlap costs a conflicted rebase."""
    a, b = (g + "**" if g.endswith("/") else g for g in (first.strip(), second.strip()))
    if a == b or guard.glob_to_re(a).match(b) or guard.glob_to_re(b).match(a):
        return True
    if _WILD.search(a) and _WILD.search(b):
        pa, pb = _WILD.split(a, maxsplit=1)[0], _WILD.split(b, maxsplit=1)[0]
        return pa.startswith(pb) or pb.startswith(pa)
    return False


def overlap(cfg) -> list[dict]:
    armed = []
    for ticket, worker in load(cfg)["workers"].items():
        state = _state(worker) if worker["state"] != "retired" else None
        if state is None or state.get("status") in ("done", "aborted"):
            continue
        scope = [*state.get("allowed_paths", []), *(a["glob"] for a in state.get("amendments", []))]
        armed.append((worker["spawned_at"], ticket, scope))
    armed.sort()
    collisions = []
    for index, (_, later, later_scope) in enumerate(armed):
        for _, earlier, earlier_scope in armed[:index]:
            paths = [[x, y] for x in later_scope for y in earlier_scope if globs_collide(x, y)]
            if paths:
                collisions.append({"hold": later, "with": earlier, "paths": paths})
    return collisions


# ── retire ───────────────────────────────────────────────────────────────────────────


def _save_drafts(cfg, slot: Path, drafts: list[str]) -> str | None:
    """Copy the slot's drafts to the same paths in the main checkout. Never overwrites."""
    for rel in drafts:
        source, dest = slot / rel, cfg.root / rel
        if source.is_symlink() or not source.is_file():
            return f"{rel} in {slot} is not a plain file: copy it by hand, then retire again"
        if dest.exists() and dest.read_bytes() != source.read_bytes():
            return f"{dest} exists with other content: move one of them, then retire again"
    for rel in drafts:
        dest = cfg.root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(slot / rel, dest)
    return None


def retire(cfg, ticket: str, force: bool) -> tuple[int, dict]:
    registry = load(cfg)
    worker = _worker(registry, ticket)
    current = (_state(worker) or {}).get("status")
    if not force and current not in ("done", "aborted"):
        raise FleetError(f"{ticket} is {current or 'not armed yet'}: retire only a done or aborted ticket "
                         "(or --force, on the human's word)")
    slot = Path(worker["slot"])
    rc, out = _run(["git", "status", "--porcelain", "--branch", "--untracked-files=all"], cwd=slot)
    lines = out.splitlines()
    branch, pushed = _branch_line(lines[0]) if rc == 0 and lines else ("", True)
    if not force and current == "done" and branch.startswith("chore/") and not pushed:
        return 1, {"error": f"{ticket}'s signals branch {branch} is not on origin under its own name, so "
                            "retiring now would leave its commit on no branch anyone sees. Tell the worker: "
                            f"`git push -u origin {branch}`, then retire again",
                   "branch": lines[0].removeprefix("## ")}
    dirty = [line for line in lines[1:] if line.strip()]
    if rc != 0 or dirty:
        return 1, {"error": f"{slot} is dirty and was not returned: let the worker ship the signals chore PR "
                            "(or commit and push what is there), then retire again", "dirty": dirty[:10]}
    drafts = _drafts(cfg, slot)
    refused = _save_drafts(cfg, slot, drafts)
    if refused:
        return 1, {"error": refused}
    _run(["tmux", "kill-window", "-t", worker["window"]])
    worker["state"] = "dead"
    for rel in drafts:  # moved, not copied: the returned slot keeps no second copy
        (slot / rel).unlink(missing_ok=True)
    rc, out = _give_back(cfg, slot, worker.get("lease_id"))
    if rc == 0:
        worker["state"] = "retired"
    _save(cfg, registry)
    if rc != 0:
        return 1, {"error": f"the slot was not returned: {out.strip()[-300:]}"}
    returned: dict = {"ticket": ticket, "returned": str(slot)}
    if drafts:
        returned["drafts_saved"] = drafts
    return 0, returned


# ── prs ──────────────────────────────────────────────────────────────────────────────

_PR_FIELDS = "number,state,mergeStateStatus,url,statusCheckRollup"
_FAILED = frozenset({"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"})
_CLOSED = frozenset({"MERGED", "CLOSED"})


def _pr_row(cfg, worker: dict, kind: str, ref: str) -> dict:
    """One forge read for one PR, unless it was already seen merged or closed."""
    row: dict = {"ticket": worker["ticket"], "kind": kind}
    if kind == "signals":
        row["branch"] = ref
    cached = worker.setdefault("pr_closed", {}).get(kind)
    if cached:
        return {**row, **cached}
    rc, out = _run(["gh", "pr", "view", ref, "--json", _PR_FIELDS], cwd=cfg.root)
    try:
        view = json.loads(out) if rc == 0 else None
    except json.JSONDecodeError:
        view = None
    if view is None:
        return {**row, "state": "no PR", "next": f"no PR found for {ref}: look at the worker"}
    checks = view.get("statusCheckRollup") or []
    seen = {"number": view.get("number"), "state": view.get("state"), "merge_state": view.get("mergeStateStatus"),
            "url": view.get("url"),
            "failing": sorted(c.get("name") or c.get("context") or "?" for c in checks
                              if (c.get("conclusion") or c.get("state")) in _FAILED)}
    if seen["state"] in _CLOSED:
        worker["pr_closed"][kind] = seen
    return {**row, **seen}


def _pr_next(cfg, row: dict) -> str | None:
    """What an open PR needs, or None. Classify a red check before anyone touches it."""
    if row["state"] == "no PR":
        return row["next"]
    if row["state"] != "OPEN":
        return None
    branch = (cfg.raw.get("project") or {}).get("default_branch", "main")
    steps = []
    if row["merge_state"] == "DIRTY":
        steps.append(f"conflict: git merge origin/{branch} locally (the store keeps both sides), push")
    elif row["merge_state"] == "BEHIND":
        steps.append("behind the default branch: update the branch")
    if row["failing"]:
        steps.append(f"red: {', '.join(row['failing'])}: classify first (a flake: one fresh run; code the diff "
                     "does not touch: update the branch; the diff's own code: a commit)")
    return "; ".join(steps) or None


def _branch_row(cfg, worker: dict, kind: str, branch: str, default: str) -> dict:
    """A branch on ``origin`` against the default branch, read from git (no forge)."""
    row: dict = {"ticket": worker["ticket"], "kind": kind, "branch": branch}
    remote, base = f"origin/{branch}", f"origin/{default}"
    if proc.git(cfg.root, "rev-parse", "--verify", "--quiet", remote)[0] != 0:
        return {**row, "state": "not pushed", "next": f"{branch} is not on origin: look at the worker"}
    if proc.git(cfg.root, "merge-base", "--is-ancestor", remote, base)[0] == 0:
        return {**row, "state": "merged"}
    if proc.git(cfg.root, "merge-base", "--is-ancestor", base, remote)[0] == 0:
        return {**row, "state": "fast-forward",
                "next": f"ready: the human merges it (`git push origin {remote}:{default}`), or says to"}
    rc, _ = proc.git(cfg.root, "merge-tree", "--write-tree", base, remote)
    if rc == 0:
        how = ("a local merge of origin/{0} in a scratch worktree of the main checkout (the store keeps both "
               "sides), pushed to {1}" if kind == "signals" else
               "the worker merges or rebases on origin/{0} and pushes; then it is a fast-forward")
        return {**row, "state": "behind", "next": "behind the default branch: " + how.format(default, branch)}
    return {**row, "state": "conflict",
            "next": f"conflicts with origin/{default}: the worker merges origin/{default} locally and pushes"}


def _branch_prs(cfg, registry: dict) -> tuple[int, dict]:
    default = (cfg.raw.get("project") or {}).get("default_branch", "main")
    proc.git(cfg.root, "fetch", "--quiet", "origin")  # best effort: the rows say what is known
    rows = []
    for _, worker in sorted(registry["workers"].items()):
        if worker.get("branch"):
            rows.append(_branch_row(cfg, worker, "feature", worker["branch"], default))
        if worker.get("chore_branch"):
            rows.append(_branch_row(cfg, worker, "signals", worker["chore_branch"], default))
    attention = [row for row in rows if row.get("next")]
    return (1 if attention else 0), {"forge": "none", "branches": rows, "attention": attention}


def prs(cfg) -> tuple[int, dict]:
    registry = load(cfg)
    forge = (cfg.raw.get("review") or {}).get("forge") or "github"
    if forge == "none":
        return _branch_prs(cfg, registry)
    if forge != "github":
        raise FleetError(f"h fleet prs reads forge github or none, not {forge!r}")
    rows = []
    for _, worker in sorted(registry["workers"].items()):
        if worker.get("pr"):
            rows.append(_pr_row(cfg, worker, "feature", str(worker["pr"])))
        if worker.get("chore_branch"):
            rows.append(_pr_row(cfg, worker, "signals", worker["chore_branch"]))
    _save(cfg, registry)
    attention = []
    for row in rows:
        step = _pr_next(cfg, row)
        if step:
            row["next"] = step
            attention.append(row)
        else:
            row.pop("next", None)
    return (1 if attention else 0), {"prs": rows, "attention": attention}


# ── reserve-id ───────────────────────────────────────────────────────────────────────


def _ids_in(names, pattern: str) -> set[str]:
    return {Path(n).stem for n in names if re.fullmatch(pattern, Path(n).stem)}


def reserve_id(cfg, ticket: str) -> dict:
    """The next ticket id for a follow-up of ``ticket``, reserved in the registry.

    Every id in use counts: the main checkout's tracker folder, every live slot's, every branch
    on ``origin`` (a chore branch carries a new ticket before it merges), and earlier
    reservations. The new id keeps ``ticket``'s prefix and takes the next number.
    """
    import ticket as ticket_mod

    registry = load(cfg)
    _worker(registry, ticket)
    match = re.fullmatch(r"(.*?)(\d+)", ticket)
    if not match:
        raise FleetError(f"{ticket} ends in no number: give the new ticket an id by hand")
    prefix = match.group(1)
    folder = ticket_mod.tracker(cfg)["dir"]
    used: set[str] = set(registry.get("reserved", {}))
    roots = [cfg.root] + [Path(w["slot"]) for w in registry["workers"].values() if w["state"] != "retired"]
    for root in roots:
        if (root / folder).is_dir():
            used |= _ids_in((p.name for p in (root / folder).glob("*.md")), cfg.ticket_pattern)
    proc.git(cfg.root, "fetch", "--quiet", "origin")
    rc, refs = proc.git(cfg.root, "for-each-ref", "--format=%(refname)", "refs/remotes/origin")
    for ref in refs.split() if rc == 0 else []:
        rc, names = proc.git(cfg.root, "ls-tree", "--name-only", f"{ref}:{folder}")
        if rc == 0:
            used |= _ids_in(names.split(), cfg.ticket_pattern)
    numbers = [int(m.group(1)) for u in used if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", u))]
    new = f"{prefix}{max(numbers, default=0) + 1}"
    if not cfg.is_ticket(new):
        raise FleetError(f"{new} does not match project.ticket_pattern: give the new ticket an id by hand")
    registry.setdefault("reserved", {})[new] = {"for": ticket, "at": _now().isoformat(timespec="seconds")}
    _save(cfg, registry)
    return {"ticket": ticket, "reserved": new, "next": f"put {new} in the answer to {ticket}'s routing question"}


# ── scorecard and scan ───────────────────────────────────────────────────────────────


def scorecard(cfg, ticket: str, store: Path) -> dict:
    records = _records(store)
    mine = [r for r in records if r.get("ticket") == ticket and r.get("at")]
    if not mine:
        raise FleetError(f"no signals for {ticket} in {store}")
    answered = {(r.get("detail") or {}).get("ref"): r["at"] for r in records if r["type"] == "resolution" and r.get("at")}
    pauses = [r for r in mine if r["type"] == "human_pause"]
    waits = [(_when(answered[p["id"]]) - _when(p["at"])).total_seconds() for p in pauses if p.get("id") in answered]
    # An answer may come hours after the ticket's own last record (it is the human's time,
    # recorded under the pause's ref): without it the total could be smaller than the wait.
    times = [_when(r["at"]) for r in mine] + [_when(answered[p["id"]]) for p in pauses if p.get("id") in answered]
    return {"ticket": ticket, "total_minutes": _minutes(min(times), max(times)),
            "human_wait_minutes": int(sum(waits) // 60), "pauses": len(pauses), "open_pauses": len(pauses) - len(waits),
            "failed_attempts": sum(1 for r in mine if r["type"] == "ac_iteration"),
            "unattributed_gaps": unattributed_gaps(records, mine, pauses, answered, settings(cfg)["gap_minutes"])}


def unattributed_gaps(records: list[dict], mine: list[dict], pauses: list[dict], answered: dict,
                      gap_minutes: int) -> list[dict]:
    """Silences longer than ``gap_minutes`` that no open pause accounts for.

    The wait between a question and its answer is the human's. A ticket can also sit with no
    question open (a merge nobody came for, a long gate, a stalled worker). That time is not
    guessed to be anyone's: it is listed, with the record on each side, for a human to label.
    """
    refs = {p.get("id") for p in pauses}
    answers = [r for r in records if r["type"] == "resolution" and r.get("at")
               and (r.get("detail") or {}).get("ref") in refs]
    points, seen = [], set()
    for record in sorted([*mine, *answers], key=lambda r: _when(r["at"])):
        if id(record) not in seen:
            seen.add(id(record))
            points.append(record)
    open_spans = [(_when(p["at"]), _when(answered[p["id"]]) if p.get("id") in answered else None) for p in pauses]
    gaps = []
    for before, after in itertools.pairwise(points):
        start, end = _when(before["at"]), _when(after["at"])
        if (end - start).total_seconds() <= gap_minutes * 60:
            continue
        if any(asked <= start and (done is None or start < done) for asked, done in open_spans):
            continue
        if _gate_covers(after, start, gap_minutes):
            continue
        gaps.append({"minutes": _minutes(start, end), "after": before.get("id"), "before": after.get("id")})
    return gaps


def _gate_covers(record: dict, start: datetime.datetime, gap_minutes: int) -> bool:
    """The silence that ends at ``record`` was a gate: a ``gate_run`` (written when the run
    ends) that started no more than ``gap_minutes`` after the silence did."""
    if record.get("type") != "gate_run":
        return False
    try:
        began = _when((record.get("detail") or {})["started"])
    except (KeyError, TypeError, ValueError):
        return False
    return (began - start).total_seconds() <= gap_minutes * 60


def scan_places(cfg, ticket: str, store: Path, handoff: Path | None) -> list[str]:
    """Where the ticket's records or its handoff hold a secret or configured personal data.

    The places and the kind only, never the value: the output goes to a terminal and a log.
    """
    import review

    patterns = list(review.SECRET_PATTERNS)
    for name, rx in sorted(((cfg.raw.get("review") or {}).get("scan_patterns") or {}).items()):
        patterns.append((f"personal data ({name})", re.compile(rx)))
    places = []
    if store.is_file():
        for number, line in enumerate(store.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            try:
                if json.loads(line).get("ticket") != ticket:
                    continue
            except (json.JSONDecodeError, AttributeError):
                continue
            places += [f"{store.name}:{number}: {label}" for label, rx in patterns if rx.search(line)]
    if handoff is not None and handoff.is_file():
        for number, line in enumerate(handoff.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            places += [f"{handoff.name}:{number}: {label}" for label, rx in patterns if rx.search(line)]
    return places


# ── command line ─────────────────────────────────────────────────────────────────────


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="h fleet", description="parallel /ticket-run workers under one lead")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("spawn")
    p.add_argument("ticket")
    p.add_argument("--model", default=None)
    p.add_argument("--effort", default=None, choices=EFFORTS)
    p.add_argument("--permission-mode", default=None, choices=PERMISSION_MODES)
    p = sub.add_parser("watch")
    p.add_argument("--interval", type=int, default=None)
    p.add_argument("--silent-minutes", type=int, default=None)
    p.add_argument("--once", action="store_true")
    sub.add_parser("status").add_argument("--json", action="store_true")
    p = sub.add_parser("answer")
    p.add_argument("ticket")
    p.add_argument("--ref", required=True)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--text")
    group.add_argument("--resend", action="store_true")
    p = sub.add_parser("tell")
    p.add_argument("ticket")
    p.add_argument("--text", required=True)
    p = sub.add_parser("compact")
    p.add_argument("ticket")
    p.add_argument("--timeout", type=int, default=None)
    p.add_argument("--continue-only", action="store_true")
    sub.add_parser("overlap")
    p = sub.add_parser("retire")
    p.add_argument("ticket")
    p.add_argument("--force", action="store_true")
    sub.add_parser("prs")
    sub.add_parser("reserve-id").add_argument("ticket")
    p = sub.add_parser("inspect")
    p.add_argument("ticket")
    p.add_argument("--lines", type=int, default=30)
    sub.add_parser("interrupt").add_argument("ticket")
    p = sub.add_parser("relaunch")
    p.add_argument("ticket")
    p.add_argument("--fresh", action="store_true")
    p.add_argument("--force", action="store_true", help="another start after a second death (the human's word)")
    for name in ("scorecard", "scan"):
        p = sub.add_parser(name)
        p.add_argument("ticket")
        p.add_argument("--store", type=Path, default=None)
        if name == "scan":
            p.add_argument("--handoff", type=Path, default=None)
    return parser


def _store_for(cfg, ticket: str, store: Path | None) -> Path:
    if store is not None:
        return store
    worker = load(cfg)["workers"].get(ticket)
    if worker and worker["state"] != "retired" and Path(worker["slot"]).is_dir():
        return _slot_store(cfg, worker)
    return cfg.signals_store


def _dispatch(cfg, args) -> tuple[int, dict | str]:
    conf = settings(cfg)
    if args.cmd == "spawn":
        return 0, spawn(cfg, args.ticket, args.model, args.effort, args.permission_mode)
    if args.cmd == "watch":
        return 0, watch(cfg, args.interval or conf["interval"], args.silent_minutes or conf["silent_minutes"], args.once)
    if args.cmd == "status":
        report = status(cfg)
        return 0, (report if args.json else _table(report))
    if args.cmd == "answer":
        out = answer(cfg, args.ticket, args.ref, args.text, args.resend)
        return (0 if out["delivered"] else 1), out
    if args.cmd == "tell":
        out = tell(cfg, args.ticket, args.text)
        return (0 if out["delivered"] else 1), out
    if args.cmd == "compact":
        return compact(cfg, args.ticket, args.timeout or conf["compact_timeout"], 5, args.continue_only)
    if args.cmd == "overlap":
        found = overlap(cfg)
        return (1 if found else 0), {"collisions": found}
    if args.cmd == "retire":
        return retire(cfg, args.ticket, args.force)
    if args.cmd == "prs":
        return prs(cfg)
    if args.cmd == "reserve-id":
        return 0, reserve_id(cfg, args.ticket)
    if args.cmd == "inspect":
        return 0, inspect(cfg, args.ticket, args.lines)
    if args.cmd == "interrupt":
        out = interrupt(cfg, args.ticket)
        return (0 if out["delivered"] else 1), out
    if args.cmd == "relaunch":
        return 0, relaunch(cfg, args.ticket, args.fresh, args.force)
    if args.cmd == "scorecard":
        return 0, scorecard(cfg, args.ticket, _store_for(cfg, args.ticket, args.store))
    # scan: in any checkout (a worker runs it on itself before it pushes its signals branch)
    import state as state_mod

    handoff = args.handoff
    if handoff is None:
        st = state_mod.read(cfg, args.ticket) or {}
        handoff = cfg.root / st["handoff"] if st.get("handoff") else None
    places = scan_places(cfg, args.ticket, args.store or cfg.signals_store, handoff)
    return (1 if places else 0), {"ticket": args.ticket, "scan": "failed" if places else "ok", "findings": places}


def main(cfg, argv: list[str]) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit:
        return 2
    try:
        code, out = _dispatch(cfg, args)
    except FleetError as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    except Exception as exc:  # a state error from a slot, a bad config value
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}))
        return 2
    print(out if isinstance(out, str) else json.dumps(out, indent=2, ensure_ascii=False))
    return code
