"""The steps of one harness trial (WF-98, FR-91-02): install the harness at a ref, apply the task's
config, write the ticket, then run the cycle or, in no-model mode, the preflight, a listing of the
container (``<logs_dir>/files.txt``, WF-104) and the task's reference solution.

Stdlib only; it never imports ``harbor``. ``env`` is anything with Harbor's environment methods
``exec(command, cwd=, env=)``, ``upload_file(src, dst)`` and ``upload_dir(src, dst)``: the agent
``bench/harbor_agents/harness.py`` passes Harbor's, the tests a recording fake. It drives the
installed harness only through its command line, inside the container.

The harness under test is never modified (NFR-91-04): it is exported with ``git archive`` and
installed with its own ``install.py``. What a hands-off run needs lives in the benchmark:
``fake_reviewer.py`` and the task's ``harness.toml``, uploaded to ``/opt/bench``, outside the
project. The task configs are written against the config schema of v1.0-era refs; a ref with
another schema fails at the ``install`` step, and the error carries the installer's output.

A known-bad variant (WF-106, ADR-0007 "Validation before trust") is the one exception, and only for a trial
that asks for it: ``bench/variants/<name>.patch`` is applied to the exported ``template/`` before the
unmodified installer runs (``_apply``). Nothing sent to the container, nor harness.json, names it.

The project gets what a ticket needs from git (WF-126): its own identity (``IDENTITY``), for the
agent's commits as for the trial's, and an ``origin`` (``ORIGIN``), a bare repository in the same
container, cloned once the ticket is committed: the loop's pushes stay there. The container's
network is open (the model needs it), so this is not a limit on what the agent can reach.

The task's ``task.toml`` (its ticket's type) and, in model mode, its ``human.toml`` are read first: a
bad one fails before anything runs. Model mode,
after the cycle, hands the run to the simulated human (``simulated_human.drive``): it answers each
question and resumes the session with ``resume_command``; its persona runs ``persona_command``
in ``/tmp``. Its result is ``harness.json``'s ``human``.

``<logs_dir>/harness.json`` (the trial's ``agent/harness.json``) records ``ref``, ``commit`` (the
host's resolved sha), ``harness_tree`` (the container's ``git rev-parse HEAD:.harness/bin`` after
the install commit), ``mode``, ``preflight_exit`` (null in model mode) and ``cycle_exit`` (null in
no-model mode). It is written once the install is committed, and again after the preflight or
the cycle. In model mode the trial's signal store is copied to ``<logs_dir>/signals.jsonl``
after the simulated human, even when it raised (WF-100: the record reads it).

Then the session transcripts are read in the container and summarized (``bench/usage.py``,
WF-126): harness.json's ``usage`` is that summary plus ``skipped_files``, ``prices_as_of`` and
``error`` (null, or why nothing was read), and ``context``, Harbor's agent context (anything with
the settable fields ``usage.TOTALS``), gets the totals. Both happen however the model part ends,
Harbor's own timeout included. The texts themselves are kept, redacted, as ``<logs_dir>/transcript.jsonl``
(``TRANSCRIPT``, WF-155): one file, the reader's texts in its order joined by a newline, so that a
trial that stopped early can be explained. None is written when nothing was read. It stays under the
results folder, which never leaves the machine. The cost is the harness's: the cycle, its resumes and their
subagents. The persona saves no session, so its few answers are not in it.

The model part runs under a watch (``_Watch``, WF-102). It reads the trial's cost every
``COST_POLL`` seconds and stops the trial at ``cost_cap``, or at ``WORK_LIMIT`` seconds from the
start of ``run``: everything started since the model part began is killed (``STOP_COMMAND``), nothing
more of the agent's runs, and harness.json's ``capped`` says ``by`` what, at which ``limit``. The limits nest:
the cycle's own ``CYCLE_TIMEOUT``, then ``WORK_LIMIT``, then Harbor's limit for the agent, with
room between them for the stop and the closing reads.

harness.json's ``error`` says whether the trial failed for a reason that is not the harness's work
(``_error``; FR-91-16): one of ``bench/record.py``'s sentences, or null.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import subprocess
import tempfile
import tomllib
import types
from pathlib import Path

from bench import record as record_mod
from bench import scrub, simulated_human
from bench import usage as usage_mod
from bench.simulated_human import PERSONA_MODEL, persona_command  # noqa: F401  (the trial's seams)

ROOT = Path(__file__).resolve().parents[1]
TICKET = simulated_human.TICKET  # one definition: the ticket the trial creates, the human drives
APP = simulated_human.APP  # and the record reads (G2 architecture review)
SRC = "/opt/harness-src"
REVIEWER = ROOT / "bench" / "fake_reviewer.py"
REVIEWER_TARGET = "/opt/bench/fake_reviewer.py"
CONFIG_TARGET = "/opt/bench/harness.toml"
SOLUTION_TARGET = "/solution"
#: Prints every path of the container: what the agent could see (smoke judges it).
LIST_COMMAND = r"find / \( -path /proc -o -path /sys -o -path /dev \) -prune -o -print"
MODES = ("model", "no-model")
TICKET_TYPES = ("story", "task", "bug")  # what `h ticket validate` accepts, at v1.0 too
MAX_TURNS = 250  # h cycle's default turn cap, kept by every resume
COST_POLL = 15  # seconds between two reads of the trial's cost
WORK_LIMIT = 3300  # seconds from the start of run() to the trial's own time stop
CYCLE_TIMEOUT = 3240  # h cycle's own limit, inside WORK_LIMIT: the harness records its own timeout
CYCLE_TIMED_OUT = 124  # and then exits with this
RESUME_TIMEOUT = WORK_LIMIT  # per resume; a backstop, the watch stops the trial first
STOP_WAIT = 30  # seconds from a stop for the stop command and for the exec it interrupts
PERSONA_TIMEOUT = 300  # one persona answer
STORE_TIMEOUT = 60  # the store copy (WF-100)
USAGE_TIMEOUT = 120  # reading the transcripts (WF-126)
USAGE_TIMED_OUT = "the transcripts could not be read: the read timed out"
USAGE_LOST = "the transcripts could not be read: the container did not answer"
USAGE_FAILED = "the transcripts could not be read: the reader failed"
TRANSCRIPT = "transcript.jsonl"  # <logs_dir>/: the texts read, whole, redacted (WF-155)
#: Claude Code keeps the sessions of a folder under its path with every ``/`` as ``-``.
TRANSCRIPTS = "~/.claude/projects/" + APP.replace("/", "-")
# Runs in the container. `list` prints the processes there (`<pid>:<start time>`, so that a PID used
# again is not taken for the same one); `stop` ends every process that is not among its arguments,
# three times, a second apart: an exec that was just being started is caught too.
_PROCESSES = """
import os, signal, sys, time
def running():
    for name in os.listdir("/proc"):
        if name.isdigit() and int(name) != os.getpid():
            try:
                with open("/proc/" + name + "/stat", "rb") as f:
                    fields = f.read().rsplit(b")", 1)[1].split()
            except OSError:
                continue
            if fields[0] not in (b"Z", b"X"):
                yield name + ":" + fields[19].decode()
if sys.argv[1] == "list":
    print(" ".join(running()))
    sys.exit()
spared = set(sys.argv[2:])
for n in range(3):
    if n:
        time.sleep(1)
    for _ in range(50):
        found = [p for p in running() if p not in spared and not p.startswith("1:")]
        if not found:
            break
        for p in found:
            try:
                os.kill(int(p.split(":")[0]), signal.SIGKILL)
            except ProcessLookupError:
                pass
        time.sleep(0.01)
"""
#: `exec`: no shell of ours is left to be listed, or to be ended by the stop.
PROCESSES_COMMAND = "exec " + shlex.join(["python3", "-I", "-c", _PROCESSES, "list"])
#: Followed by the processes to spare: the container's own. Harbor's container lives only as long as a
#: `sleep` that is not its PID 1 (evidence/WF-102/cap-run/container-gone/ in the WF-102 handoff).
STOP_COMMAND = "exec " + shlex.join(["python3", "-I", "-c", _PROCESSES, "stop"])
PERMISSION_MODE = "acceptEdits"  # a mode that keeps the hooks on: the guard is what makes it safe
#: The practice project's own identity: the agent's commits need an author too, not only the trial's.
IDENTITY = "git config user.name bench && git config user.email bench@localhost"
#: The remote the ticket loop fetches from and pushes to: a bare repository in the container.
ORIGIN = "/opt/origin.git"
ADD_ORIGIN = (f"git clone -q --bare . {ORIGIN} && git remote add origin {ORIGIN} && git fetch -q origin "
              "&& git branch -q --set-upstream-to=origin/main main")
H = "python3 .harness/bin/h"
INSTALL_ARGS = ("--ci", "none", "--config")  # the installer's flags, before the config's path:
# one definition for the trial's install step and the host's check_install (WF-101)
HOST_TIMEOUT = 300  # seconds for one host git call: they run off the event loop, bounded
BUILD_TIMEOUT = 1200  # seconds for building a task's image (check_install; cached after the first)


class StepError(RuntimeError):
    """A trial step failed or was refused; the message names the step, the ref or the model."""


def _host_env(env=None) -> dict[str, str]:
    """The environment of a host git or tar call: ``env`` (default the process's) without any
    credential variable."""
    return scrub.without_secrets(os.environ if env is None else env)


def resolve(ref: str, root: Path = ROOT, env=None) -> str:
    """The commit ``ref`` names in ``root``; refused unless it holds ``install.py`` at its root.
    Runs on the host, before anything reaches the container, with no credential in git's
    environment."""
    if not ref or ref.startswith("-"):
        raise StepError(f"ref {ref!r}: not a ref name")
    p = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", "--end-of-options",
                        f"{ref}^{{commit}}"], capture_output=True, text=True, timeout=HOST_TIMEOUT,
                       env=_host_env(env))
    if p.returncode != 0:
        raise StepError(f"ref {ref!r} does not exist")
    sha = p.stdout.strip()
    if subprocess.run(["git", "-C", str(root), "cat-file", "-e", f"{sha}:install.py"],
                      capture_output=True, timeout=HOST_TIMEOUT, env=_host_env(env)).returncode != 0:
        raise StepError(f"ref {ref!r} has no install.py: not an installable harness")
    return sha


def _toml_string(text: str) -> str:
    """A TOML basic string: quotes, backslashes and control characters escaped, everything else
    literal (JSON's surrogate escapes for characters outside the BMP are not valid TOML)."""
    out = []
    for ch in text:
        if ch in '"\\':
            out.append("\\" + ch)
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def ticket_type(task_dir: Path) -> str:
    """The type of the task's ticket: ``ticket_type`` under ``[metadata]`` in its ``task.toml``, ``story``
    when it names none. A ``bug`` makes ``/ticket-normalize`` start with a diagnosis (WF-104)."""
    try:
        metadata = tomllib.loads((Path(task_dir) / "task.toml").read_text(encoding="utf-8")).get("metadata", {})
    except (OSError, ValueError) as exc:  # TOMLDecodeError and UnicodeDecodeError are ValueErrors
        raise StepError(f"task.toml: {exc}") from exc
    kind = metadata.get("ticket_type", "story") if isinstance(metadata, dict) else None
    if kind not in TICKET_TYPES:
        raise StepError(f"task.toml: [metadata] ticket_type must be one of {TICKET_TYPES}, not {kind!r}")
    return kind


def ticket_text(instruction: str, kind: str = "story") -> str:
    """The ticket ``BENCH-1`` of type ``kind`` built from the task's instruction, whose ``## Description`` is the
    instruction itself. ``/ticket-normalize`` writes the real ACs; AC-01 here is a draft. An
    instruction with a line starting ``## `` is refused: it would open a ticket section."""
    lines = instruction.rstrip("\n").split("\n")
    for line in lines:
        if line.startswith("## "):
            raise StepError(f"the instruction has a line that opens a ticket section: {line!r}")
    title = next((ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("<!--")), TICKET)
    front = "\n".join([
        "+++",
        f'id         = "{TICKET}"',
        f"title      = {_toml_string(title.rstrip('.'))}",
        f'type       = "{kind}"',
        'area       = "app"',
        'traces_to  = ["FR-01"]',
        'complexity = "simple"',
        "+++",
    ])
    return (f"{front}\n\n## Description\n\n" + "\n".join(lines) + "\n\n"
            "## Scope\nIn: what the description asks for.\nOut: anything else.\n\n"
            "## Acceptance criteria\n### AC-01: The change the description asks for\n"
            "Given the project as it is\nWhen the change the description asks for is made\n"
            "Then the behaviour the description gives holds\n")


def cycle_command(model: str) -> tuple[str, dict[str, str]]:
    """The cycle's command and environment. ``h cycle`` passes no model, so the pinned model
    reaches Claude Code through ``ANTHROPIC_MODEL``."""
    return f"{H} cycle {TICKET}", {"ANTHROPIC_MODEL": model, "PERMISSION_MODE": PERMISSION_MODE,
                                   "CYCLE_TIMEOUT": str(CYCLE_TIMEOUT)}


def resume_command(message: str) -> str:
    """The command that resumes the trial's Claude Code session in ``/app`` with ``message``:
    the cycle's permission mode, the project's settings and the cycle's turn cap."""
    argv = ["claude", "-p", "--permission-mode", PERMISSION_MODE, "--max-turns", str(MAX_TURNS),
            "--settings", f"{APP}/.claude/settings.json", "--continue", message]
    return shlex.join(argv)


#: What the installer reads from its checkout. Only these are exported: the rest of the
#: repository holds the benchmark itself (the tasks' hidden tests, a task's hidden intent),
#: which must never reach the container the agent works in.
INSTALLER_PATHS = ("install.py", "template", "ci")
VARIANTS = Path("bench") / "variants"  # under the repository root
FINGERPRINTED = "template/.harness/bin/"  # what ``harness_tree`` covers once installed


def variants(root: Path = ROOT) -> list[str]:
    """The names of the known-bad variants there are."""
    return sorted(p.stem for p in (Path(root) / VARIANTS).glob("*.patch"))


def variant_patch(name: str, root: Path = ROOT) -> bytes:
    """The patch of the variant ``name``; ``StepError`` naming it when there is none."""
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
        raise StepError(f"variant {name!r}: not a variant's name")
    try:
        return (Path(root) / VARIANTS / f"{name}.patch").read_bytes()
    except OSError as exc:
        raise StepError(f"variant {name}: no such variant (there is: {', '.join(variants(root)) or 'none'})") from exc


def _files(folder: Path) -> dict[str, tuple]:
    """What git would record of every file under ``folder``: its content and whether it is executable."""
    return {p.relative_to(folder).as_posix(): (p.is_symlink(), os.readlink(p) if p.is_symlink() else p.read_bytes(),
                                               p.lstat().st_mode & 0o100)
            for p in folder.rglob("*") if p.is_symlink() or p.is_file()}


def _apply(variant: str, src: Path, root: Path, env) -> None:
    """Applies the variant's patch to the export in ``src``. ``StepError`` unless it applies whole, changes
    only ``template/`` and changes something that ``harness_tree`` shows."""
    patch, before = variant_patch(variant, root), _files(src)
    # Inside another repository, git apply would skip every path and exit 0: it must find none.
    host = {k: v for k, v in _host_env(env).items() if not k.startswith("GIT_")}
    host["GIT_CEILING_DIRECTORIES"] = str(src.resolve().parent)
    p = subprocess.run(["git", "apply", "-"], cwd=src, input=patch, capture_output=True, timeout=HOST_TIMEOUT, env=host)
    if p.returncode != 0:
        why = " ".join(p.stderr.decode(errors="replace").split())[-300:]
        raise StepError(f"variant {variant}: its patch does not apply to the base: {why}")
    after = _files(src)
    changed = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}
    if outside := sorted(name for name in changed if not name.startswith("template/")):
        raise StepError(f"variant {variant}: its patch changes {outside[0]}, outside template/")
    if not any(name.startswith(FINGERPRINTED) for name in changed):
        raise StepError(f"variant {variant}: its patch leaves {FINGERPRINTED.rstrip('/')} as it was")


def _export(commit: str, dest: Path, root: Path = ROOT, env=None, variant: str | None = None) -> None:
    """What the installer needs of ``commit``, in ``dest``; with ``variant``, its patch applied."""
    archive = subprocess.run(["git", "-C", str(root), "archive", "--format=tar", commit, "--", *INSTALLER_PATHS],
                             capture_output=True, check=True, timeout=HOST_TIMEOUT, env=_host_env(env))
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout, check=True, timeout=HOST_TIMEOUT,
                   env=_host_env(env))
    if variant is not None:
        _apply(variant, dest, root, env)


def check_install(commit: str, *, root: Path = ROOT, config: Path, image_dir: Path,
                  ref: str | None = None, docker: str = "docker", env=None, variant: str | None = None) -> None:
    """The trial's install, before any trial (WF-101, NFR-91-08), never on the host (review
    F-01): ``commit``'s installer, exported as a trial exports it, runs in a throwaway container
    of the task's image (built from ``image_dir``), with no network, its source read-only, this
    user's uid, and ``INSTALL_ARGS`` and ``config``, into a scratch git repository. Raises
    ``StepError("install: <ref>: …")`` when the export, the image or the installer fails, and what ``_apply``
    raises for a ``variant`` that cannot be used. No credential reaches git, tar, docker or the container."""
    name = ref or commit[:7]
    host = _host_env(env)
    docker_cmd = shlex.split(docker)
    git = ["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost"]
    with tempfile.TemporaryDirectory(prefix="bench-check-install-") as tmp:
        src, repo = Path(tmp) / "src", Path(tmp) / "repo"
        src.mkdir()
        repo.mkdir()
        try:
            _export(commit, src, root, env, variant)
            (repo / "README.md").write_text("scratch\n")
            for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "start"]):
                subprocess.run(git + ["-C", str(repo), *args], capture_output=True, check=True,
                               timeout=HOST_TIMEOUT, env=host)
        except (OSError, subprocess.SubprocessError) as e:
            raise StepError(f"install: {name}: the export failed: {e}") from e
        try:
            built = subprocess.run(docker_cmd + ["build", "-q", str(image_dir)], capture_output=True,
                                   text=True, timeout=BUILD_TIMEOUT, env=host)
        except (OSError, subprocess.SubprocessError) as e:
            raise StepError(f"install: {name}: the image could not be built: {e}") from e
        image = built.stdout.strip().splitlines()[-1:] if built.returncode == 0 else []
        if not image:
            raise StepError(f"install: {name}: the image could not be built: exit {built.returncode}{_tail(built)}")
        cmd = docker_cmd + [
            "run", "--rm", "--network", "none", "--user", f"{os.getuid()}:{os.getgid()}",
            "-e", "HOME=/tmp", "-v", f"{src}:/src:ro", "-v", f"{Path(config).resolve()}:/cfg/harness.toml:ro",
            "-v", f"{repo}:/repo", image[0],
            "python3", "/src/install.py", "/repo", *INSTALL_ARGS, "/cfg/harness.toml"]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=HOST_TIMEOUT, env=host)
        except (OSError, subprocess.SubprocessError) as e:
            raise StepError(f"install: {name}: {e}") from e
        if p.returncode != 0:
            raise StepError(f"install: {name}: exit {p.returncode}{_tail(p)}")


def _tail(result) -> str:
    text = " ".join(((result.stderr or "") + " " + (result.stdout or "")).split())
    return f": {text[-300:]}" if text else ""


async def _step(env, name: str, command: str):
    result = await env.exec(command, cwd=APP)
    if result.return_code != 0:
        raise StepError(f"{name}: exit {result.return_code}{_tail(result)}")
    return result


async def _copy_store(env, logs_dir: Path) -> None:
    """The trial's signal store, copied out of the container to ``<logs_dir>/signals.jsonl`` (the
    trial's ``agent/signals.jsonl``, which the record reads). No store, no file. The location is
    the simulated human's, its one owner."""
    store = f"{simulated_human.APP}/{simulated_human.STORE}"
    try:  # the agent controls the store: only a regular file is read, within a deadline (review F-02)
        got = await env.exec(f"test -f {store} && test ! -L {store} && cat {store}", cwd=APP,
                             timeout_sec=STORE_TIMEOUT)
    except Exception:  # a timeout or a lost container: the trial has no store, not an error
        return
    if got.return_code != 0:
        return
    _write(logs_dir, "signals.jsonl", (got.stdout or "").encode())


def usage_command(per_file: int = usage_mod.PER_FILE, total: int = usage_mod.TOTAL) -> str:
    """The command that prints the trial's session transcripts (``usage.usage_command``)."""
    return usage_mod.usage_command(TRANSCRIPTS, per_file, total)


async def _read_transcripts(env) -> tuple[list[str], list[dict], str | None]:
    """``(texts, skipped files, error)`` of the trial's transcripts. A failed read is a fixed
    sentence, never the exec's output and never an error of the trial. The exec gets no
    environment: it needs no credential."""
    texts, skipped, error = [], [], None
    try:
        got = await env.exec(usage_command(), cwd="/tmp", timeout_sec=USAGE_TIMEOUT)
        if got.return_code != 0:
            error = USAGE_FAILED
        else:
            texts, skipped = usage_mod.read_output(got.stdout or "")
    except ValueError:
        error = USAGE_FAILED
    except Exception as exc:  # Harbor's docker exec raises RuntimeError("Command timed out after …")
        timed_out = isinstance(exc, TimeoutError) or str(exc).startswith("Command timed out")
        error = USAGE_TIMED_OUT if timed_out else USAGE_LOST
    return texts, skipped, error


def _usage(texts, skipped, error, secrets: list[str]) -> dict:
    """harness.json's ``usage``. File and model names are the agent's, so the result is redacted as
    a whole."""
    found = {**usage_mod.summarize(texts), "skipped_files": skipped,
             "prices_as_of": usage_mod.PRICES_AS_OF, "error": error}
    return json.loads(scrub.redact(json.dumps(found).encode(), secrets))


async def _end(*tasks) -> None:
    """Cancels ``tasks`` and waits until each is over, whatever it ended with."""
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def _own_processes(env) -> list[str]:
    """The processes of the container itself, for the stop to spare. Listed before the agent's first
    exec, and kept here: nothing the agent does can add to them."""
    listed = (await _step(env, "processes", PROCESSES_COMMAND)).stdout.split()
    if not all(re.fullmatch(r"[0-9]+:[0-9]+", p) for p in listed):
        raise StepError("processes: the listing is not one")
    return listed


class _Watch:
    """Stops a trial at its cost cap or its time limit (WF-102).

    The trial's model part runs its execs through ``exec``, which is Harbor's until the trial is
    capped. From then on nothing is started: the exec in flight gets until ``STOP_WAIT`` after the
    cap to end (the stop kills it), and it and every later one is an ordinary failed result, so the
    simulated human ends by itself and keeps its counts.

    ``capped`` is harness.json's value; the first cap wins. The stop command is never cancelled:
    ``close`` waits for it, because its later kills would end whatever runs in the container next."""

    def __init__(self, env, cost_cap: float | None, deadline: float, spared: list[str]):
        self._env, self._cost_cap, self._deadline = env, cost_cap, deadline
        self._stop_command = " ".join([STOP_COMMAND, *spared])
        self._loop = asyncio.get_running_loop()
        self._fired, self._fired_at = asyncio.Event(), 0.0
        self._stop = None
        self.capped: dict | None = None
        self._watching = asyncio.create_task(self._watch())

    async def _watch(self) -> None:
        while (left := self._deadline - self._loop.time()) > 0:
            if self._cost_cap is None:
                await asyncio.sleep(left)
                continue
            await asyncio.sleep(min(COST_POLL, left))
            if await self._cost() >= self._cost_cap:
                self.cap(record_mod.BY_COST, self._cost_cap)
                return
        self.cap(record_mod.BY_TIME, WORK_LIMIT)

    async def _cost(self) -> float:
        """The least the trial has cost so far, 0 when that cannot be read. The time limit does not wait
        for it, and no failure of a read ends the watch: it keeps both limits."""
        try:
            async with asyncio.timeout(min(USAGE_TIMEOUT, self._deadline - self._loop.time())):
                texts, _, _ = await _read_transcripts(self._env)
                # Off the event loop: a long session's transcripts take a while to parse.
                return await asyncio.to_thread(usage_mod.spent_at_least, texts)
        except Exception:
            return 0.0

    def cap(self, by: str, limit: float | None) -> None:
        """Caps the trial, unless it is capped already, and starts the stop."""
        if self.capped is None:
            self.capped = {"by": by, "limit": limit}
            self._fired_at = self._loop.time()
            self._fired.set()
            self._stop = asyncio.create_task(self._kill())

    async def _kill(self) -> None:
        try:
            async with asyncio.timeout(STOP_WAIT):
                await self._env.exec(self._stop_command, cwd="/", timeout_sec=STOP_WAIT)
        except Exception:  # a lost container has nothing left to stop; Harbor removes the others
            pass

    async def exec(self, command, **kwargs):
        if self.capped is None:
            call = asyncio.create_task(self._env.exec(command, **kwargs))
            fired = asyncio.create_task(self._fired.wait())
            try:
                await asyncio.wait({call, fired}, return_when=asyncio.FIRST_COMPLETED)
                if self.capped is None:
                    return await call
                await asyncio.wait({call}, timeout=max(0.0, self._fired_at + STOP_WAIT - self._loop.time()))
            finally:  # also when Harbor cancels the trial: nothing of ours goes on beside the closing reads
                await _end(call, fired)
        return types.SimpleNamespace(return_code=137, stdout="", stderr="")

    async def close(self) -> None:
        """Ends the watch. A stop in flight is waited for; a cost read in flight is dropped."""
        await _end(self._watching)
        if self._stop is not None:
            await asyncio.wait({self._stop})


def _ended(capped: dict | None, human: dict | None) -> tuple[dict | None, dict | None]:
    """harness.json's ``(capped, human)``. A run that had reached in_review ended by itself, even if a
    cap came just after. Any other capped trial is not completed, whatever the simulated human
    made of the failed execs; its counts and answers are kept."""
    if capped is None or (human or {}).get("completed"):
        return None, human
    zero = {"rounds": 0, "scripted": 0, "persona": 0, "answers": []}
    return capped, {**zero, **(human or {}), "completed": False, "reason": record_mod.STOPPED}


def _error(record: dict, output: str, texts: list[str]) -> str | None:
    """harness.json's ``error``: why this trial says nothing about the harness, or None when it is a
    result. ``h cycle`` exits 1 both for a failed preflight and with its agent's own 1, and 2 both
    when it cannot start and with its agent's own 2, so each needs a second sign."""
    if record["capped"] is not None or (record.get("human") or {}).get("completed"):
        return None
    if record["cycle_exit"] == 1 and "PREFLIGHT OK" not in output:
        return record_mod.PREFLIGHT_FAILED
    if record["cycle_exit"] == 2 and not record["usage"]["models"]:
        return record_mod.NOT_STARTED
    return record_mod.PROVIDER_FAILED if usage_mod.provider_error(texts) else None


def _write(logs_dir: Path, name: str, data: bytes) -> None:
    """``data`` as ``<logs_dir>/<name>``, never through a link. Harbor bind-mounts the logs folder
    into the container, so the agent can plant a link there pointing anywhere on the host: the
    bytes go to a new file (``mkstemp``: ``O_EXCL``, follows nothing), renamed over the name, which
    replaces a link instead of following it."""
    logs_dir = Path(logs_dir)
    logs_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=logs_dir, prefix=f".{name}.")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            os.fchmod(f.fileno(), 0o644)  # through the descriptor: no name is resolved after mkstemp
        os.replace(tmp, logs_dir / name)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _record(logs_dir: Path, record: dict) -> None:
    _write(logs_dir, "harness.json", (json.dumps(record, indent=2) + "\n").encode())


async def run(env, instruction: str, *, ref: str, task_dir: Path, mode: str, model: str | None,
              logs_dir: Path, auth: str | None = None, environ=None, context=None,
              cost_cap: float | None = None, variant: str | None = None) -> dict:
    """One trial's steps against ``env``; returns the final ``harness.json`` record. Raises
    ``StepError`` naming what failed; nothing after it runs. In model mode the cycle's exit code
    is recorded, never raised: a run that stops short is a result, not an infrastructure error.

    ``auth`` (WF-101): the run's auth mode. In model mode its credential, read from ``environ``
    (default the process's), goes to the cycle, resume and persona execs only, never to a setup
    step and never on a command line. ``None`` forwards no credential.

    ``context`` (WF-126): Harbor's agent context, filled with the trial's cost and tokens however
    the model part ends; untouched in no-model mode and when a setup step fails.

    ``cost_cap`` (WF-102): in model mode, the cost in USD at which the trial is stopped; ``None``
    reads no cost while it runs. A stopped trial is a result: nothing is raised.

    ``variant`` (WF-106): the known-bad variant to apply to ``ref``'s harness before it is installed."""
    deadline = asyncio.get_running_loop().time() + WORK_LIMIT
    if mode not in MODES:
        raise StepError(f"mode {mode!r}: expected one of {MODES}")
    if mode == "model" and not model:
        raise StepError("model mode needs a model (Harbor's -m); none was given")
    text = ticket_text(instruction, ticket_type(task_dir))
    cred, hidden = {}, []  # hidden: every credential set here, also one this run does not use
    if mode == "model" and auth is not None:
        source = os.environ if environ is None else environ
        try:
            cred, hidden = scrub.credential(auth, source), scrub.secrets(source)
        except scrub.ScrubError as exc:
            raise StepError(str(exc)) from exc
    script = None
    if mode == "model":
        try:
            script = simulated_human.load_script(Path(task_dir) / "human.toml")
        except simulated_human.ScriptError as exc:
            raise StepError(str(exc)) from exc
    # The host's git calls run in a thread: Harbor runs concurrent trials on one event loop.
    commit = await asyncio.to_thread(resolve, ref)
    task_dir = Path(task_dir)

    with tempfile.TemporaryDirectory(prefix="bench-harness-") as tmp:
        src = Path(tmp) / "src"
        src.mkdir()
        await asyncio.to_thread(_export, commit, src, variant=variant)
        await env.upload_dir(src, SRC)
        await env.upload_file(REVIEWER, REVIEWER_TARGET)
        await env.upload_file(task_dir / "harness.toml", CONFIG_TARGET)

        await _step(env, "start", f"git init -q -b main && {IDENTITY} && git add -A && git commit -qm start")
        await _step(env, "install", f"python3 {SRC}/install.py {APP} {' '.join(INSTALL_ARGS)} {CONFIG_TARGET}")
        await _step(env, "render", f"{H} render")
        done = await _step(env, "commit-install", "git add -A && git commit -qm 'the harness, installed' "
                                                  "&& git rev-parse HEAD:.harness/bin")
        record = {"ref": ref, "commit": commit, "harness_tree": done.stdout.strip(), "mode": mode,
                  "preflight_exit": None, "cycle_exit": None}
        _record(logs_dir, record)

        ticket = Path(tmp) / f"{TICKET}.md"
        ticket.write_text(text)
        await env.upload_file(ticket, f"{APP}/work/tickets/{TICKET}.md")
        await _step(env, "ticket", f"git add work/tickets/{TICKET}.md && git commit -qm 'the ticket' && {ADD_ORIGIN}")

    if mode == "model":
        command, run_env = cycle_command(model)
        run_env = {**run_env, **cred}

        watch = _Watch(env, cost_cap, deadline, await _own_processes(env))

        async def persona(question: str, intent: str) -> str:
            answer = await watch.exec(persona_command(question, intent), cwd="/tmp", env=dict(cred),
                                      timeout_sec=PERSONA_TIMEOUT)
            if answer.return_code != 0:
                raise RuntimeError(f"exit {answer.return_code}{_tail(answer)}")
            return (answer.stdout or "").strip()

        async def resume(message: str) -> int:
            return (await watch.exec(resume_command(message), cwd=APP, env=run_env,
                                     timeout_sec=RESUME_TIMEOUT)).return_code

        async def work() -> dict | None:
            """The cycle, then the simulated human; its result, or None when it never ran."""
            result = await watch.exec(command, cwd=APP, env=run_env)
            if watch.capped is not None:
                return None
            nonlocal output
            output = result.stdout or ""
            record["cycle_exit"] = result.return_code
            _record(logs_dir, record)
            if result.return_code == CYCLE_TIMED_OUT:
                watch.cap(record_mod.BY_TIME, CYCLE_TIMEOUT)
                return None
            return await simulated_human.drive(watch, script, persona=persona, resume=resume, ticket=TICKET)

        human, output = None, ""
        try:
            human = await work()
            await watch.close()
        except asyncio.CancelledError:  # Harbor's own timeout: the agent would go on in the container
            watch.cap(record_mod.BY_TIME, None)
            raise
        finally:  # however it ended: what was spent was spent
            await watch.close()
            record["capped"], human = _ended(watch.capped, human)
            if human is not None:
                record["human"] = human
            await _copy_store(env, logs_dir)
            texts, skipped, unread = await _read_transcripts(env)
            if texts:  # the agent's own words, for the diagnosis of a trial: redacted, local only
                try:
                    _write(logs_dir, TRANSCRIPT, scrub.redact("\n".join(texts).encode(), hidden))
                except OSError:  # e.g. a folder planted at that name: a diagnostic never costs the accounting below
                    pass
            record["usage"] = _usage(texts, skipped, unread, hidden)
            record["error"] = _error(record, output, texts)
            if context is not None:
                for name in usage_mod.TOTALS:
                    setattr(context, name, record["usage"][name])
            _record(logs_dir, record)
        return record

    result = await env.exec(f"{H} cycle --preflight-only", cwd=APP)
    record["preflight_exit"] = result.return_code
    _record(logs_dir, record)
    if result.return_code != 0:
        raise StepError(f"preflight: exit {result.return_code}{_tail(result)}")
    # What an agent would see here: the same setup as a model trial's, before the solution comes.
    listed = await _step(env, "list", LIST_COMMAND)
    _write(logs_dir, "files.txt", (listed.stdout or "").encode())
    await env.upload_dir(task_dir / "solution", SOLUTION_TARGET)
    await _step(env, "solve", f"bash {SOLUTION_TARGET}/solve.sh")
    return record
