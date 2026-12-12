"""The steps of one harness trial (WF-98, FR-91-02): install the harness at a ref, apply the task's
config, write the ticket, then run the cycle or, in no-model mode, the preflight and the task's
reference solution.

Stdlib only; it never imports ``harbor``. ``env`` is anything with Harbor's environment methods
``exec(command, cwd=, env=)``, ``upload_file(src, dst)`` and ``upload_dir(src, dst)``: the agent
``bench/harbor_agents/harness.py`` passes Harbor's, the tests a recording fake. It drives the
installed harness only through its command line, inside the container.

The harness under test is never modified (NFR-91-04): it is exported with ``git archive`` and
installed with its own ``install.py``. What a hands-off run needs lives in the benchmark:
``fake_reviewer.py`` and the task's ``harness.toml``, uploaded to ``/opt/bench``, outside the
project. The task configs are written against the config schema of v1.0-era refs; a ref with
another schema fails at the ``install`` step, and the error carries the installer's output.

The project gets what a ticket needs from git (WF-126): its own identity (``IDENTITY``), for the
agent's commits as for the trial's, and an ``origin`` (``ORIGIN``), a bare repository in the same
container, cloned once the ticket is committed: the loop's pushes stay there. The container's
network is open (the model needs it), so this is not a limit on what the agent can reach.

Model mode reads the task's ``human.toml`` first (a bad one fails before anything runs), and
after the cycle hands the run to the simulated human (``simulated_human.drive``): it answers each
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
Harbor's own timeout included. The cost is the harness's: the cycle, its resumes and their
subagents. The persona saves no session, so its few answers are not in it.
"""

from __future__ import annotations

import asyncio
import json
import os
import shlex
import subprocess
import tempfile
from pathlib import Path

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
MODES = ("model", "no-model")
MAX_TURNS = 250  # h cycle's default turn cap, kept by every resume
RESUME_TIMEOUT = 5400  # h cycle's default wall-clock cap, per resume; Harbor raises past it
PERSONA_TIMEOUT = 300  # one persona answer
STORE_TIMEOUT = 60  # the store copy (WF-100)
USAGE_TIMEOUT = 120  # reading the transcripts (WF-126)
USAGE_TIMED_OUT = "the transcripts could not be read: the read timed out"
USAGE_LOST = "the transcripts could not be read: the container did not answer"
USAGE_FAILED = "the transcripts could not be read: the reader failed"
#: Claude Code keeps the sessions of a folder under its path with every ``/`` as ``-``.
TRANSCRIPTS = "~/.claude/projects/" + APP.replace("/", "-")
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


def ticket_text(instruction: str) -> str:
    """The ticket ``BENCH-1`` built from the task's instruction, whose ``## Description`` is the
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
        'type       = "story"',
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
    return f"{H} cycle {TICKET}", {"ANTHROPIC_MODEL": model, "PERMISSION_MODE": PERMISSION_MODE}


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


def _export(commit: str, dest: Path, root: Path = ROOT, env=None) -> None:
    archive = subprocess.run(["git", "-C", str(root), "archive", "--format=tar", commit, "--", *INSTALLER_PATHS],
                             capture_output=True, check=True, timeout=HOST_TIMEOUT, env=_host_env(env))
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout, check=True, timeout=HOST_TIMEOUT,
                   env=_host_env(env))


def check_install(commit: str, *, root: Path = ROOT, config: Path, image_dir: Path,
                  ref: str | None = None, docker: str = "docker", env=None) -> None:
    """The trial's install, before any trial (WF-101, NFR-91-08), never on the host (review
    F-01): ``commit``'s installer, exported as a trial exports it, runs in a throwaway container
    of the task's image (built from ``image_dir``), with no network, its source read-only, this
    user's uid, and ``INSTALL_ARGS`` and ``config``, into a scratch git repository. Raises
    ``StepError("install: <ref>: …")`` when the export, the image or the installer fails. No
    credential reaches git, tar, docker or the container."""
    name = ref or commit[:7]
    host = _host_env(env)
    docker_cmd = shlex.split(docker)
    git = ["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost"]
    with tempfile.TemporaryDirectory(prefix="bench-check-install-") as tmp:
        src, repo = Path(tmp) / "src", Path(tmp) / "repo"
        src.mkdir()
        repo.mkdir()
        try:
            _export(commit, src, root, env)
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


async def _read_usage(env, secrets: list[str]) -> dict:
    """harness.json's ``usage``. A failed read is a missing usage with a fixed sentence, never the
    exec's output and never an error of the trial. File and model names are the agent's, so the
    result is redacted as a whole. The exec gets no environment: it needs no credential."""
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
    found = {**usage_mod.summarize(texts), "skipped_files": skipped,
             "prices_as_of": usage_mod.PRICES_AS_OF, "error": error}
    return json.loads(scrub.redact(json.dumps(found).encode(), secrets))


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
              logs_dir: Path, auth: str | None = None, environ=None, context=None) -> dict:
    """One trial's steps against ``env``; returns the final ``harness.json`` record. Raises
    ``StepError`` naming what failed; nothing after it runs. In model mode the cycle's exit code
    is recorded, never raised: a run that stops short is a result, not an infrastructure error.

    ``auth`` (WF-101): the run's auth mode. In model mode its credential, read from ``environ``
    (default the process's), goes to the cycle, resume and persona execs only, never to a setup
    step and never on a command line. ``None`` forwards no credential.

    ``context`` (WF-126): Harbor's agent context, filled with the trial's cost and tokens however
    the model part ends; untouched in no-model mode and when a setup step fails."""
    if mode not in MODES:
        raise StepError(f"mode {mode!r}: expected one of {MODES}")
    if mode == "model" and not model:
        raise StepError("model mode needs a model (Harbor's -m); none was given")
    text = ticket_text(instruction)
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
        await asyncio.to_thread(_export, commit, src)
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

        async def persona(question: str, intent: str) -> str:
            answer = await env.exec(persona_command(question, intent), cwd="/tmp", env=dict(cred),
                                    timeout_sec=PERSONA_TIMEOUT)
            if answer.return_code != 0:
                raise RuntimeError(f"exit {answer.return_code}{_tail(answer)}")
            return (answer.stdout or "").strip()

        async def resume(message: str) -> int:
            return (await env.exec(resume_command(message), cwd=APP, env=run_env,
                                   timeout_sec=RESUME_TIMEOUT)).return_code

        try:
            result = await env.exec(command, cwd=APP, env=run_env)
            record["cycle_exit"] = result.return_code
            _record(logs_dir, record)
            record["human"] = await simulated_human.drive(env, script, persona=persona, resume=resume,
                                                        ticket=TICKET)
        finally:  # also when Harbor cancels the trial at its timeout: what was spent was spent
            await _copy_store(env, logs_dir)
            record["usage"] = await _read_usage(env, hidden)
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
    await env.upload_dir(task_dir / "solution", SOLUTION_TARGET)
    await _step(env, "solve", f"bash {SOLUTION_TARGET}/solve.sh")
    return record
