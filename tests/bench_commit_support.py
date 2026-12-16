"""Fixtures shared by the WF-110 tests (a run's data, committed through its own PR).

Not a test module (``unittest discover`` collects only ``test*.py``).

``with_origin`` gives a world an ``origin``: a bare repository on disk whose address is a GitHub one, which git's
own configuration maps to the disk. Its default branch has moved on since this checkout last fetched. Git's
configuration is the world's own (``git config --get remote.origin.url`` gives the GitHub address, ``git remote
get-url`` the disk's), the fake gh prints a PR's address, and both can be told to fail, hang or act
at a subcommand (``w.tell``). Nothing here reaches the network."""

import contextlib
import datetime
import hashlib
import importlib
import json
import os
import shutil
import subprocess
from unittest import mock

from bench_ab_support import (GIT, HOME, TIP, TOKENS, _tool, ab_mod, argv, captured, rev, run, run_dirs, tool_records, world)

URL = "https://github.com/me/x.git"
PR = "https://github.com/me/x/pull/7"
ALWAYS = ["a/records.jsonl", "b/records.jsonl", "manifest.json", "noise-floor.json", "report.md"]
FLOOR_RECORDS = ["floor/a/records.jsonl", "floor/b/records.jsonl"]
AUTHOR = "workflow-bench <bench@localhost>"

# What would send git or gh to another repository, or show it other content.
ELSEWHERE = ("GIT_DIR", "GIT_WORK_TREE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR",
             "GIT_NAMESPACE", "GIT_PREFIX", "GIT_REPLACE_REF_BASE", "GIT_GRAFT_FILE", "GIT_SHALLOW_FILE", "GIT_AUTHOR_DATE",
             "GIT_COMMITTER_DATE", "GH_REPO", "GH_HOST")

# The body of the fake git and gh: logs the call, then does what the plan says for its subcommand.
TOLD = """
import subprocess, time
words, skip = [], False
for word in sys.argv[1:]:
    if skip or word in ('-C', '-c'):
        skip = not skip
    elif not word.startswith('-'):
        words.append(word)
name = {tool!r} + ' ' + ' '.join(words[:{words}])
try:  # before any open(): a closed descriptor 0 would be taken by the first file
    stdin = '/dev/null' if os.path.samestat(os.fstat(0), os.stat(os.devnull)) else 'not /dev/null'
except OSError:
    stdin = 'closed'
log = {{'tool': {tool!r}, 'argv': sys.argv[1:], 'stdin': stdin, 'cwd': os.getcwd(),
       'vars': {{k: os.environ.get(k) for k in {names!r}}}, 'prompt': os.environ.get('GIT_TERMINAL_PROMPT')}}
open({log!r}, 'a').write(json.dumps(log) + '\\n')
plan = json.load(open({plan!r}))
told = plan.get(name, {{}})
for path, text in (told.get('write') or {{}}).items():
    open(path, 'w').write(text)
if '--body-file' in sys.argv:  # what gh would post, read as late as gh reads it
    source = sys.argv[sys.argv.index('--body-file') + 1]
    open({body!r}, 'w').write((sys.stdin if source == '-' else open(source)).read())
print(told.get('says', ''), file=sys.stderr, end='')
if 'sleep' in told:
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
    if 'pids' in told:
        open(told['pids'], 'w').write(f'{{os.getpid()}} {{child.pid}}\\n')
    time.sleep(told['sleep'])
if 'exit' in told:
    sys.exit(told['exit'])
"""


def publish_mod(case):
    """``bench.publish``, or a test failure (not an import error) while it does not exist."""
    try:
        return importlib.import_module("bench.publish")
    except ModuleNotFoundError as e:
        if e.name != "bench.publish":
            raise
        case.fail("bench.publish does not exist")


def git(where, *args, **kw):
    return subprocess.run([*GIT, "-C", str(where), *args], check=True, capture_output=True, text=True, **kw).stdout


def with_origin(case, w, default="trunk", url=URL, head_ref=False):
    """Gives ``w`` its ``origin``. ``w.tip`` is the commit its default branch moved to, ``w.known`` the one this
    checkout knows. ``head_ref``: this checkout knows which branch is the default one."""
    w.origin, w.default = w.tmp / "origin.git", default
    subprocess.run(["git", "init", "-q", "--bare", "-b", default, str(w.origin)], check=True)
    w.gitconfig = w.tmp / "gitconfig"
    w.gitconfig.write_text("")
    subprocess.run(["git", "config", "-f", str(w.gitconfig), f"url.{w.origin}.insteadOf", url], check=True)
    w.environ.update({"GIT_CONFIG_GLOBAL": str(w.gitconfig), "GIT_CONFIG_NOSYSTEM": "1", "HOME": HOME})
    own = {**w.environ, "PATH": os.environ["PATH"]}
    git(w.repo, "remote", "add", "origin", url)
    git(w.repo, "push", "-q", "origin", f"base:refs/heads/{default}", f"{TIP}:refs/heads/{TIP}", env=own)
    git(w.repo, "fetch", "-q", "origin", env=own)
    if head_ref:
        git(w.repo, "remote", "set-head", "origin", default)
    else:  # a fetch of git 2.48 makes it
        git(w.repo, "update-ref", "--no-deref", "-d", "refs/remotes/origin/HEAD")
    w.known = rev(w.repo, f"refs/remotes/origin/{default}")
    other = w.tmp / "other"
    git(w.tmp, "clone", "-q", str(w.origin), str(other))
    (other / "moved.txt").write_text("on\n")
    git(other, "add", "-A")
    git(other, "commit", "-qm", "moved on")
    git(other, "push", "-q", "origin", default)
    w.tip = rev(w.origin, default)
    # the fakes
    plan = w.tmp / "logs" / "told.json"
    plan.write_text("{}")
    w.tell = lambda told: plan.write_text(json.dumps(told))  # {"git push": {"exit": 1}, "gh pr create": …}
    real = shutil.which("git")
    said = dict(names=tuple(TOKENS) + ELSEWHERE, log=str(w.tool_log), plan=str(plan), body=str(w.gh_body))
    _tool(w.tmp / "shim" / "git", TOLD.format(tool="git", words=1, **said) + f"os.execv({real!r}, [{real!r}] + sys.argv[1:])\n")
    _tool(w.gh, TOLD.format(tool="gh", words=2, **said) + f"print({PR!r} if name == 'gh pr create' else '')\n")
    return w


def commit_world(case, tasks=("t1",), plan=None, **kw):
    publish_mod(case)
    return with_origin(case, world(case, tasks=tasks, plan=plan), **kw)


def finished(case, w, *extra, local=False, level="quick", base="base", head=TIP, now=None):
    """One run of the command; ``(exit code, stdout, stderr, its folder)``."""
    had = set(run_dirs(w))
    with mock.patch.object(ab_mod(case), "now", now) if now else contextlib.nullcontext():
        code, out, err = run(case, w, argv(w, base, head, level, *extra, local=local))
    new = [p for p in run_dirs(w) if p not in had and p.name not in ("validations", "floors")]
    case.assertLessEqual(len(new), 1, new)
    return code, out, err, new[0] if new else None


def a_run(case, w=None, **kw):
    """``(world, the folder of a finished run kept local)``."""
    w = w or commit_world(case)
    code, _, err, folder = finished(case, w, local=True, **kw)
    case.assertEqual(code, 0, err)
    return w, folder


def commit(case, w, folder, *extra, environ=None, gh=None):
    """``bench/publish.py <folder>``; ``(exit code, stdout, stderr)``."""
    mod = publish_mod(case)
    with stdin_of_its_own():
        return captured(lambda: mod.main([str(folder), "--gh", gh or str(w.gh), *extra], root=w.repo,
                                         environ=w.environ if environ is None else environ))


@contextlib.contextmanager
def stdin_of_its_own():
    """A pipe on this process's file descriptor 0, so a child that inherits it is told from one given /dev/null."""
    saved, (read, write) = os.dup(0), os.pipe()
    os.dup2(read, 0)
    try:
        yield
    finally:
        os.dup2(saved, 0)
        for fd in (saved, read, write):
            os.close(fd)


def branch_of(folder):
    return f"bench/results-{folder.name}"


def refs(where):
    """Every ref of a repository but the results branches and what this checkout knows of a remote."""
    out = git(where, "for-each-ref", "--format=%(refname) %(objectname)").splitlines()
    return [line for line in out if not line.startswith(("refs/remotes/", "refs/heads/bench/results-"))]


def results_branches(where):
    return git(where, "for-each-ref", "--format=%(refname:short)", "refs/heads/bench/").splitlines()


def objects(where):
    return git(where, "count-objects", "-v")


def calls(w, tool, *words):
    """The logged calls of ``tool`` whose arguments contain ``words`` one after another."""
    found = [r for r in tool_records(w, tool)]
    return [r for r in found if any(tuple(r["argv"][i:i + len(words)]) == words for i in range(len(r["argv"])))]


def tree(where, ref):
    """``{path: bytes}`` that ``ref`` adds to its parent; fails on any other kind of change."""
    out = {}
    for line in git(where, "diff", "--no-renames", "--name-status", f"{ref}^", ref).splitlines():
        kind, path = line.split("\t")
        assert kind == "A", line
        out[path] = subprocess.run(["git", "-C", str(where), "show", f"{ref}:{path}"], check=True, capture_output=True).stdout
    return out


def state(w):
    """What a commit of a run's data must not change, read from outside, plus what is on ``origin``."""
    dot = w.repo / ".git"
    index = hashlib.sha256((dot / "index").read_bytes()).hexdigest()  # before git status, which may refresh it
    return {"index": index, "config": (dot / "config").read_text(), "HEAD": (dot / "HEAD").read_text(),
            "FETCH_HEAD": (dot / "FETCH_HEAD").read_bytes() if (dot / "FETCH_HEAD").exists() else None,
            "refs": refs(w.repo), "origin": refs(w.origin), "status": git(w.repo, "status", "--porcelain"),
            "files": {str(p.relative_to(w.repo)): p.read_bytes() for p in sorted(w.repo.rglob("*"))
                      if p.is_file() and dot not in p.parents}}


def files(folder):
    """``{path: bytes}`` of everything in a run folder."""
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}



@contextlib.contextmanager
def nothing_committed(case, w, folder=None):
    """No branch or ref here or on ``origin``, no object added, no push, no PR and no comment, and the run folder
    as it was."""
    def seen():
        return (state(w), results_branches(w.repo), results_branches(w.origin), objects(w.repo), objects(w.origin),
                len(calls(w, "git", "push")), len(tool_records(w, "gh")), files(folder) if folder else None)
    before = seen()
    yield
    case.assertEqual(before, seen())


def stopped(case, w, folder, name, kind, *secrets):
    """Committing ``folder`` is refused for a hit of ``kind`` in the file ``name``; none of ``secrets`` is repeated."""
    with nothing_committed(case, w, folder):
        code, out, err = commit(case, w, folder)
    case.assertEqual((code, out), (2, ""), err)
    lines = [line for line in err.splitlines() if name in line]
    case.assertEqual(len(lines), 1, err)
    case.assertIn(kind, lines[0])
    for secret in secrets:
        case.assertNotIn(secret, err)


def committed(case, w, folder):
    """Committing ``folder`` works."""
    code, out, err = commit(case, w, folder)
    case.assertEqual((code, err), (0, ""))
    case.assertEqual(results_branches(w.origin), [branch_of(folder)])


def edited(path, data):
    """Appends ``data`` (bytes) to the file ``path``, for a ``with`` block."""
    @contextlib.contextmanager
    def manager():
        before = path.read_bytes()
        path.write_bytes(before + data)
        try:
            yield
        finally:
            path.write_bytes(before)
    return manager()


def clock(start=datetime.datetime(2026, 12, 14, 15, 0, 0, tzinfo=datetime.timezone.utc)):
    """A clock that moves a minute every time it is read."""
    times = iter(start + datetime.timedelta(minutes=n) for n in range(1000))
    return lambda: next(times)


def printed_command(err):
    """The command a failed step prints: from its one indented line to the end (a PR's text has lines of its own)."""
    assert err.count("\n  ") == 1, err
    return err[err.index("\n  "):].strip()
