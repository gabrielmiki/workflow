"""Fixtures shared by the WF-101 tests (bench/ab.py, the ab command).

Not a test module (``unittest discover`` collects only ``test*.py``).

- ``world(case, …)``: a temporary world for one run of the command: a test git repository with
  the refs ``base``, ``TIP``, ``noinstall`` and ``badinstall``, a suite of copies of plain-feature,
  fake ``docker`` and ``gh`` programs, a PATH shim that logs the environment of every ``git`` and
  ``tar``, the fake Harbor's logs, and the environment ``ab.main`` is handed. Every log is outside
  the results folder.
- ``run(case, w, argv)``: ``ab.main`` in-process with ``sys.stdin`` a closed stream; returns
  ``(exit code, stdout, stderr)``.

Since WF-103 a run first needs the base's noise floor. ``run`` plants one of zeros that matches the
command line, in the world's own ``floors`` folder, so no trial is added to the runs of the other
tickets' tests; the WF-103 tests turn it off (``w.plant = False``).

Since WF-110 a run needs a machine label (the world's ``BENCH_MACHINE``) and commits its data through its
own PR: ``argv`` is ``--local`` unless told otherwise, so no other ticket's test commits or pushes. ``run``
fakes the account and the host name, which the privacy scan looks for.
"""

import contextlib
import importlib
import importlib.util
import io
import json
import os
import pwd
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path
from unittest import mock

from bench_smoke_support import ROOT, TASK, FAKE  # noqa: F401  (ROOT is on sys.path from here on)

HARNESS_AGENT = "bench.harbor_agents.harness:HarnessAgent"
LIST_AGENT = "bench.harbor_agents.list_files:ListFiles"
SMOKE_AGENTS = ["oracle", "nop", LIST_AGENT, HARNESS_AGENT]
VARS = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN")
TOKENS = {"CLAUDE_CODE_OAUTH_TOKEN": "oauth-VALUE-11aa22bb33cc",
          "ANTHROPIC_API_KEY": "apikey-VALUE-44dd55ee66ff",
          "ANTHROPIC_AUTH_TOKEN": "authtk-VALUE-77gg88hh99ii"}
MODEL = "claude-sonnet-5-5"
TIP = "tip"  # the fixture's second branch; never `head`: a case-insensitive filesystem (macOS) reads it as `HEAD`
USER, HOME, HOST = "jdoe", "/home/jdoe", "thinkpad.lan"  # what ``run`` says this account and machine are
GIT = ["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost"]


def ab_mod(case):
    """``bench.ab``, or a test failure (not an import error) while it does not exist."""
    try:
        return importlib.import_module("bench.ab")
    except ImportError as e:
        case.fail(f"bench.ab is not importable: {e}")


def _tool(path, body):
    """An executable Python program at ``path`` running ``body`` (``sys`` and ``os`` imported)."""
    path.write_text(f"#!{sys.executable}\nimport json, os, sys\n" + textwrap.dedent(body))
    path.chmod(0o755)
    return path


def _env_line(tool, log):
    """A program line appending ``{tool, argv, vars}`` (the credential variables) to ``log``."""
    return (f"open({str(log)!r}, 'a').write(json.dumps({{'tool': {tool!r}, 'argv': sys.argv[1:], "
            f"'vars': {{k: os.environ.get(k) for k in {VARS!r}}}}}) + '\\n')\n")


def _git(repo, *args):
    subprocess.run(GIT + ["-C", str(repo), *args], check=True, capture_output=True)


INSTALL_OK = ("import json, os, sys\n"
              "log = os.environ.get('INSTALL_ENV_LOG')\n"
              "if log:\n"
              f"    open(log, 'a').write(json.dumps({{k: os.environ.get(k) for k in {VARS!r}}}) + '\\n')\n")


def make_repo(root):
    """A git repository (``install.py``, ``template/``, ``ci/``) with four branches: ``base`` and ``TIP`` (an installer that succeeds and
    logs its environment's credential variables to ``$INSTALL_ENV_LOG``), ``noinstall`` (no
    installer) and ``badinstall`` (an installer that exits 1)."""
    repo = root / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "base", str(repo)], check=True)
    (repo / "install.py").write_text(INSTALL_OK)
    for folder in ("template", "ci"):  # the export archives install.py, template/ and ci/
        (repo / folder).mkdir()
        (repo / folder / "README.md").write_text(f"{folder}\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "switch", "-qc", TIP)
    (repo / "README.md").write_text(f"{TIP}\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", TIP)
    _git(repo, "switch", "-qc", "badinstall")
    (repo / "install.py").write_text("import sys\nsys.exit(1)\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "bad")
    _git(repo, "switch", "-q", "base")
    _git(repo, "switch", "-qc", "noinstall")
    (repo / "install.py").unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "none")
    _git(repo, "switch", "-q", "base")
    return repo


def make_suite(root, names):
    """A suite of copies of plain-feature named ``names`` (its harness.toml and human.toml too)."""
    suite = root / "suite"
    suite.mkdir()
    for name in names:
        shutil.copytree(TASK, suite / name)
    return suite


def rev(repo, ref):
    return subprocess.run(["git", "-C", str(repo), "rev-parse", f"{ref}^{{commit}}"],
                          capture_output=True, text=True, check=True).stdout.strip()


# The fake docker: `info` exits with the world's docker_exit; `build` prints an image id; `run`
# runs the container's command on this machine with each `-v host:container[:ro]` path mapped
# back (a stand-in for the container at the Docker boundary; WF-101 review F-01).
FAKE_DOCKER = textwrap.dedent("""\
    args = sys.argv[1:]
    if args[:1] == ['build']:
        print('sha256:' + 'f' * 64)
        sys.exit(0)
    if args[:1] == ['run']:
        import subprocess
        i, mounts = 1, {}
        while args[i].startswith('-'):
            if args[i] in ('-v', '--volume'):
                host, ctr = args[i + 1].split(':')[:2]
                mounts[ctr] = host
                i += 2
            elif args[i] == '--rm' or '=' in args[i]:
                i += 1
            else:
                i += 2
        def back(a):
            for ctr, host in sorted(mounts.items(), key=lambda kv: -len(kv[0])):
                if a == ctr or a.startswith(ctr + '/'):
                    return host + a[len(ctr):]
            return a
        cmd = [back(a) for a in args[i + 1:]]
        if cmd and cmd[0] == 'python3':
            cmd[0] = sys.executable
        sys.exit(subprocess.run(cmd).returncode)
    """)


class World:
    pass


def world(case, tasks=("t1", "t2", "t3"), plan=None, docker_exit=0, gh_exit=0, with_tokens=True,
          repo=True):
    """See the module docstring. ``plan`` is the fake Harbor's FAKE_HARBOR_PLAN."""
    tmp = Path(tempfile.mkdtemp(prefix="wf101-"))
    case.addCleanup(shutil.rmtree, tmp, True)
    w = World()
    w.tmp = tmp
    w.repo = make_repo(tmp) if repo else ROOT
    w.suite = make_suite(tmp, tasks)
    w.results = tmp / "results"
    w.results.mkdir()
    w.floors, w.plant, w.planted = tmp / "floors", True, None
    logs = tmp / "logs"
    logs.mkdir()
    w.argv_log, w.env_log, w.tool_log = logs / "argv.jsonl", logs / "env.jsonl", logs / "tools.jsonl"
    w.install_log, w.gh_body = logs / "install.jsonl", logs / "gh-body.txt"
    (logs / "plan.json").write_text(json.dumps(plan or {}))
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    w.docker = _tool(bin_dir / "d-prog", _env_line("docker", w.tool_log) + FAKE_DOCKER
                     + f"sys.exit({docker_exit})\n")
    w.gh = _tool(bin_dir / "g-prog", _env_line("gh", w.tool_log) + textwrap.dedent(f"""\
        if '--body-file' in sys.argv:
            source = sys.argv[sys.argv.index('--body-file') + 1]
            open({str(w.gh_body)!r}, 'w').write((sys.stdin if source == '-' else open(source)).read())
        sys.exit({gh_exit})
        """))
    shim = tmp / "shim"
    shim.mkdir()
    for name in ("git", "tar"):
        real = shutil.which(name)
        _tool(shim / name, _env_line(name, w.tool_log)
              + f"os.execv({real!r}, [{real!r}] + sys.argv[1:])\n")
    w.harbor = shlex.join([sys.executable, str(FAKE)])
    env = {k: v for k, v in os.environ.items() if k not in VARS and k != "BENCH_MACHINE"}
    env.update({"PATH": f"{shim}{os.pathsep}{env.get('PATH', '')}",
                "FAKE_HARBOR_PLAN": str(logs / "plan.json"), "FAKE_HARBOR_ARGV": str(w.argv_log),
                "FAKE_HARBOR_ENV": str(w.env_log), "INSTALL_ENV_LOG": str(w.install_log)})
    env.update({"BENCH_MACHINE": "unlabelled", "USER": USER, "LOGNAME": USER})
    if with_tokens:
        env.update(TOKENS)
    w.environ = env
    return w


def local_flag():
    """``--local``, once the command has it (WF-110)."""
    return ["--local"] if importlib.util.find_spec("bench.publish") else []


def argv(w, base="base", head="head", level="quick", *extra, local=True):
    """The command line of a run in world ``w``. ``local=False``: the run commits its data."""
    return [base, head, "--level", level, "--tasks", str(w.suite), "--results", str(w.results),
            "--harbor", w.harbor, "--docker", str(w.docker), "--gh", str(w.gh), *floors_flag(w),
            *(local_flag() if local else []), *extra]


def floor_module():
    """``bench.floor``, or None while it does not exist."""
    try:
        return importlib.import_module("bench.floor")
    except ModuleNotFoundError as e:
        if e.name != "bench.floor":
            raise
        return None


def floors_flag(w):
    return ["--floors", str(w.floors)] if floor_module() else []


PLANTED_AT = "2026-01-02T03:04:05Z"


def plant(w, args, root, values=None):
    """Stores a noise floor for the run ``args`` describes: 0 for every measure, but ``values``. Plants
    nothing for a command line that names no ``--floors`` or that no key can be built from."""
    from bench import budget, record
    floor = floor_module()
    if floor is None or "--floors" not in args or "--level" not in args or args[args.index("--level") + 1] == "smoke":
        return
    valued = [a for a in args[2:] if a != "--local"]  # the one flag without a value
    given = dict(zip(valued[::2], valued[1::2]))
    try:
        base = rev(root, args[0])
        count, repeats = {"quick": (2, 1), "full": (None, 3)}[given["--level"]]
        cap = float(given.get("--trial-cap", budget.TRIAL_CAP))
    except (KeyError, ValueError, subprocess.CalledProcessError):
        return
    names = sorted(p.parent.name for p in Path(given["--tasks"]).glob("*/task.toml"))[:count]
    if not names:
        return
    plan = json.loads(Path(w.environ["FAKE_HARBOR_PLAN"]).read_text())
    key = floor.key(base=base, model=given.get("--model", MODEL), harbor_version="0.28.0",
                    machine=given.get("--machine") or w.environ.get("BENCH_MACHINE") or "unlabelled",
                    tasks={t: plan.get(f"{t}:checksum", f"sum-{t}") for t in names}, repeats=repeats,
                    trial_cap=cap)
    zeros = {m: 0.0 for m in record.MEASURES}
    planted = floor.Floor({**zeros, **(values or {})}, len(names) * repeats, PLANTED_AT)
    why = floor.store(Path(given["--floors"]), key, planted, [])
    if why is not None:
        raise AssertionError(f"the noise floor could not be planted: {why}")
    w.planted = planted


@contextlib.contextmanager
def _fd_capture(fd):
    """Everything written to file descriptor ``fd`` meanwhile, by this process or a child that
    inherits it (a subprocess run without capture): the list it yields gets the text."""
    got = []
    with tempfile.TemporaryFile() as f:
        saved = os.dup(fd)
        os.dup2(f.fileno(), fd)
        try:
            yield got
        finally:
            sys.__stdout__.flush()
            sys.__stderr__.flush()
            os.dup2(saved, fd)
            os.close(saved)
            f.seek(0)
            got.append(f.read().decode(errors="replace"))


@contextlib.contextmanager
def machine():
    """This process on the account ``USER`` (home ``HOME``) of the machine ``HOST``."""
    account = pwd.struct_passwd((USER, "x", os.getuid(), os.getgid(), "", HOME, "/bin/sh"))
    with mock.patch("pwd.getpwuid", return_value=account), mock.patch("socket.gethostname", return_value=HOST):
        yield


def run(case, w, args, root=None):
    """``ab.main(args, root=…, environ=w.environ)`` with stdin a closed stream; ``(code, out,
    err)``. Each of out and err is what Python printed plus what reached the file descriptor (a
    child process writing to an inherited stdout or stderr is seen too)."""
    ab = ab_mod(case)
    if w.plant:
        plant(w, args, w.repo if root is None else root)
    return captured(lambda: ab.main(args, root=w.repo if root is None else root, environ=w.environ))


def captured(call):
    """``(code, out, err)`` of ``call()`` on the machine ``machine`` describes, as ``run`` says."""
    out, err = io.StringIO(), io.StringIO()
    stdin = io.StringIO("")
    stdin.close()
    old = sys.stdin
    sys.stdin = stdin
    sys.__stdout__.flush()
    sys.__stderr__.flush()
    try:
        with _fd_capture(1) as fd_out, _fd_capture(2) as fd_err:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), machine():
                try:
                    code = call()
                except SystemExit as e:  # argparse
                    code = e.code
    finally:
        sys.stdin = old
    return code, out.getvalue() + fd_out[0], err.getvalue() + fd_err[0]


def ctrl_c(case):
    """A function that sends this process a real SIGINT, from any thread: ``_thread.interrupt_main``
    only sets a flag and does not wake a main thread waiting on a child. The handler is Python's
    own for the test, also when this process was started with SIGINT ignored."""
    import signal
    import threading
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    case.addCleanup(signal.signal, signal.SIGINT, before)
    main = threading.main_thread().ident
    return lambda: signal.pthread_kill(main, signal.SIGINT)


def _lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []


def harbor_calls(w):
    """Every ``harbor run`` argv the fake recorded, in order."""
    return _lines(w.argv_log)


def aks(call):
    return dict(call[i + 1].split("=", 1) for i, word in enumerate(call) if word == "--ak")


def opt(call, flag):
    return call[call.index(flag) + 1] if flag in call else None


def is_model(call):
    return aks(call).get("mode") == "model"


def model_calls(w):
    return [c for c in harbor_calls(w) if is_model(c)]


def env_records(w):
    """The fake Harbor's environment log: ``{kind, agent, mode, vars}`` per call."""
    return _lines(w.env_log)


def tool_records(w, tool=None):
    return [r for r in _lines(w.tool_log) if tool is None or r["tool"] == tool]


def install_records(w):
    return _lines(w.install_log)


def run_dirs(w):
    return sorted(p for p in w.results.iterdir() if p.is_dir())


def the_run(case, w):
    dirs = run_dirs(w)
    case.assertEqual(len(dirs), 1, f"expected one run folder, got {dirs}")
    return dirs[0]


def records(path):
    return _lines(path) if path.is_file() else None


def header(w, base, head, level="quick", model=MODEL, auth="subscription", machine="unlabelled"):
    b, h = rev(w.repo, base), rev(w.repo, head)
    return (f"# Benchmark {base} ({b[:7]}) → {head} ({h[:7]}): level {level}, model {model}, "
            f"auth {auth}, machine {machine}")


LEFT_OUT = "The other version's trial of the same task and repeat is left out too."


def floor_section(name, sha, values, how):
    """The report's section on the noise floor (WF-103 AC-05)."""
    from bench import record
    lines = [f"- {m}: {'n/a' if values[m] is None else format(values[m], '.2f')}\n" for m in record.MEASURES]
    return f"\n## Noise floor\n{name} ({sha[:7]}) against itself: {how}.\n\n" + "".join(lines)


def expected_report(w, run_dir, base="base", head="head", capped=(), errors=(), unstarted=(), budget=None,
                    unfinished=False, **kw):
    """The report's exact text, recomputed from the run's written records (WF-101 ACs 01, 12) and the
    lines of the three sections (WF-102). ``budget``: the ``Spent …`` line of ``## Not started``."""
    import inspect

    from bench import compare
    if unfinished and "unfinished" not in inspect.signature(compare.compare).parameters:
        raise AssertionError("compare.compare takes no unfinished keyword")
    a, b = records(run_dir / "a" / "records.jsonl"), records(run_dir / "b" / "records.jsonl")
    text = (f"Benchmark not validated for {base} ({rev(w.repo, base)[:7]}): no known-bad run has met the rule.\n\n"
            + header(w, base, head, **kw) + "\n")
    if a or b:
        text += "\n" + compare.render(compare.compare(a, b, **({"unfinished": True} if unfinished else {})))
    if w.planted:
        n = w.planted.pairs
        text += floor_section(base, rev(w.repo, base), w.planted.values,
                              f"{n} pair{'' if n == 1 else 's'}, cached, computed {PLANTED_AT}")
    if capped:
        text += "\n## Capped trials\n" + "".join(f"- {line}\n" for line in capped)
    if errors:
        text += f"\n## Errors\n{LEFT_OUT}\n\n" + "".join(f"- {line}\n" for line in errors)
    if unstarted:
        text += f"\n## Not started: the run cap\n{budget}\n{LEFT_OUT}\n\n" + "".join(f"- {line}\n" for line in unstarted)
    return text


def task_of(call):
    return Path(opt(call, "-p")).name
