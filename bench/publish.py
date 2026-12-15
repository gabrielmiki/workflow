"""A run's data leaves this machine here, and only here: the ``--pr`` comment, the commit and its PR (WF-110, ADR-0007).

    python3 bench/publish.py RUN_FOLDER [--gh CMD]

commits the data of a finished run that ``bench/ab.py`` kept local. ``ab.py`` calls the same ``send`` at a run's end.

``send``, in this order:
1. reads the run's data (``ALWAYS``, ``FLOOR``, ``VALIDATION``) once. A file that is a link, no file or too large, or one
   that is missing, is refused;
2. scans those bytes and the PR's text (``scan.py``). A hit names the file and its kind, never what was found, and
   nothing goes out: no comment, no commit;
3. posts the report as a comment, when it is given a PR;
4. commits the scanned bytes, as ``docs/benchmarks/<run id>/``, on a new branch ``bench/results-<run id>`` that starts at
   the remote's default branch. Only objects and that one ref are written: the checkout, its index and its other
   branches stay as they are. The author is always ``AUTHOR``;
5. pushes the branch to ``origin`` and opens its PR in gh's default repository (FR-91-21).

When 5 fails the branch stays, and the command that finishes the step is printed. Every process gets no credential, only
the input this module gives it (for the comment, the scanned bytes) and ``TIMEOUT`` seconds; what it wrote is never
repeated.

Stdlib only, besides the benchmark's own modules.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

if __package__ in (None, ""):  # run as a script: the repository root makes `bench` importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bench import floor, known_bad, record, scan, scrub  # noqa: E402  (known_bad: the run folder's name)

ROOT = Path(__file__).resolve().parents[1]
FOLDER = "docs/benchmarks"  # in the commit; not under bench/, where a PR runs the smoke check
REPORT, MANIFEST, NOISE, VALIDATION = "report.md", "manifest.json", "noise-floor.json", "validation.json"
ALWAYS = (REPORT, MANIFEST, NOISE, f"a/{record.RECORDS}", f"b/{record.RECORDS}")
FLOOR = (f"floor/a/{record.RECORDS}", f"floor/b/{record.RECORDS}")  # when the run computed its floor
AUTHOR = ("workflow-bench", "bench@localhost")  # git's own choice may be <username>@<host name>
TIMEOUT = 120  # seconds for one process
MAX_FILE = 8 * 1024 * 1024  # a run's data is a few KB a file
# An inherited one would send the commit, the PR or the comment to another repository (a git hook sets some of them), show
# git other content than the repository's, or date the commit.
ELSEWHERE = frozenset({
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR",
    "GIT_NAMESPACE", "GIT_PREFIX", "GIT_REPLACE_REF_BASE", "GIT_GRAFT_FILE", "GIT_SHALLOW_FILE", "GIT_AUTHOR_DATE",
    "GIT_COMMITTER_DATE", "GH_REPO", "GH_HOST"})
# The manifest's keys (NFR-91-03), and those of its two sides. ``variant`` and ``patch`` are null for a ref.
KEYS = ("run", "base", "head", "level", "model", "trial_cap", "run_cap", "auth", "harbor_version", "machine", "noise_floor",
        "started", "ended")
SIDES = {"base": ("ref", "commit"), "head": ("ref", "commit", "variant", "patch")}
_GITHUB = re.compile(r"(?:https://(?:[^/@]*@)?|ssh://git@|git@)github\.com[:/]([A-Za-z0-9-]+)/[^/]+?/?")


class Refused(Exception):
    """Nothing was committed, pushed or kept; the message names why, never what a scan found."""


class Failed(Exception):
    """A step after the checks failed; the message names the tool and how."""


def manifest(**fields) -> dict:
    """The manifest of a run, from one value for each of ``KEYS``; a side is a tuple, as ``SIDES`` says."""
    sides = {side: dict(zip(keys, fields[side], strict=True)) for side, keys in SIDES.items()}
    if set(fields) != set(KEYS):
        raise TypeError(f"not the manifest's keys: {sorted(set(fields) ^ set(KEYS))}")
    return {key: sides.get(key, fields[key]) for key in KEYS}


def here(environ) -> dict[str, str]:
    """``environ`` for a process that acts on this repository: no credential, and nothing that sends it elsewhere."""
    return {k: v for k, v in scrub.without_secrets(environ).items() if k not in ELSEWHERE}


def _call(argv, *, root, environ, what, data: bytes | None = None, index: str | None = None) -> str:
    """The output of a process; ``Failed`` naming ``what`` when it cannot run, fails or does not answer. Its whole
    process group ends with it: a child that holds the output open keeps nobody waiting."""
    name, email = AUTHOR
    env = here(environ)
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1", "TZ": "UTC", "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
                "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email, **({"GIT_INDEX_FILE": index} if index else {})})
    try:
        p = subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL if data is None else subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        raise Failed(f"{what}: {type(e).__name__}") from e
    try:
        out, _ = p.communicate(data, timeout=TIMEOUT)
    except BaseException as e:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.communicate()
        if isinstance(e, subprocess.TimeoutExpired):
            raise Failed(f"{what}: no answer in {TIMEOUT} s") from e
        raise
    if p.returncode != 0:
        raise Failed(f"{what}: exit {p.returncode}")
    return out.decode(errors="replace")


def _read(run_dir: Path, names) -> dict[str, bytes]:
    """``{name: bytes}`` of the files ``names`` of a run folder. ``Refused`` naming one that is not there or is no file."""
    found = {}
    for name in names:
        path = run_dir / name
        if any(parent.is_symlink() for parent in path.parents if run_dir in parent.parents):
            raise Refused(f"{name}: it is in a linked folder")
        data, why = floor.read_bytes(path, MAX_FILE)
        if data is None:
            raise Refused(f"{name}: {why or 'it is missing'}")
        found[name] = data
    return found


def _names(run_dir: Path) -> list[str]:
    """The run's data: what is always there, the floor's records (both or none) and the validation."""
    names = list(ALWAYS)
    if any(os.path.lexists(run_dir / name) for name in FLOOR):
        names += FLOOR
    if os.path.lexists(run_dir / VALIDATION):
        names.append(VALIDATION)
    return names


def _manifest(data: bytes, run: str) -> dict:
    """The manifest of the run ``run`` in ``data``, or ``Refused``."""
    entry, why = floor.as_object(data)
    if entry is None:
        raise Refused(f"{MANIFEST}: {why}")

    def is_side(side, keys):
        return (isinstance(side, dict) and set(side) == set(keys) and isinstance(side["ref"], str)
                and isinstance(side["commit"], str) and re.fullmatch(r"[0-9a-f]{40,64}", side["commit"]) is not None)
    if (set(entry) != set(KEYS) or entry["run"] != run or not all(isinstance(entry[k], str) for k in ("auth", "level", "model", "machine"))
            or entry["auth"] not in scrub.AUTH_VARS or not all(is_side(entry[side], keys) for side, keys in SIDES.items())):
        raise Refused(f"{MANIFEST}: it is not the manifest of this run")
    return entry


def text(entry: dict, status: str) -> str:
    """The PR's text. ``status``: the report's first line."""
    base, head = (f"`{entry[side]['ref']}` ({entry[side]['commit'][:7]})" for side in ("base", "head"))
    return (f"The data of the benchmark run `{entry['run']}` (NFR-91-03), scanned for credentials, the home path, the username and "
            f"the host name (NFR-91-09).\n\n- Base: {base}\n- Head: {head}\n- Level {entry['level']}, model {entry['model']}, "
            f"machine {entry['machine']}\n\n{status}\n")


def title(run: str) -> str:
    """Of the PR and of the commit."""
    return f"bench: results of {run}"


def _scan(texts: dict[str, bytes], environ) -> None:
    """``Refused`` naming every one of ``texts`` that holds what must not be published."""
    try:
        scanner = scan.of(environ)
    except scrub.ScrubError as e:
        raise Refused(str(e)) from e
    hits = [f"{name} holds {' and '.join(kinds)}" for name, data in texts.items() if (kinds := scanner.find(data))]
    if hits:
        raise Refused("this run's data stays on this machine:\n" + "\n".join(hits))


class _Git:
    """git in the repository ``root``."""

    def __init__(self, root, environ):
        self.root, self.environ = root, environ

    def __call__(self, *args, **kw) -> str:
        return _call(["git", *args], root=self.root, environ=self.environ, what=f"git {args[0]}", **kw).strip()


def _base(git: _Git, branch: str) -> str:
    """The commit to build on: the tip of ``origin``'s default branch or, when it cannot be reached, the last one this
    checkout knows. ``Refused`` without one, or when ``origin`` has ``branch``."""
    try:
        tips = dict(reversed(line.split("\t")) for line in git("ls-remote", "origin", "HEAD", f"refs/heads/{branch}").splitlines())
        if f"refs/heads/{branch}" in tips:
            raise Refused(f"the branch {branch} is on origin already")
        git("fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "origin", "HEAD")
        return git("rev-parse", "--verify", f"{tips.get('HEAD')}^{{commit}}")
    except Failed as e:
        for known in ("refs/remotes/origin/HEAD", "refs/remotes/origin/main"):
            try:
                return git("rev-parse", "--verify", f"{known}^{{commit}}")
            except Failed:
                continue
        raise Refused(f"there is no base for the branch: origin cannot be read ({e}), and its default branch is not known here") from e


def _commit(git: _Git, run: str, branch: str, base: str, files: dict[str, bytes]) -> None:
    """Makes ``branch``: ``base`` and one commit that adds ``files``."""
    lines = [f"100644 {git('hash-object', '-w', '--stdin', data=data)}\t{FOLDER}/{run}/{name}\n" for name, data in files.items()]
    with tempfile.TemporaryDirectory(prefix="bench-index-") as tmp:
        index = str(Path(tmp) / "index")
        git("read-tree", base, index=index)
        git("update-index", "--add", "--index-info", data="".join(lines).encode(), index=index)
        tree = git("write-tree", index=index)
    made = git("commit-tree", tree, "-p", base, data=f"{title(run)}\n".encode())
    git("update-ref", f"refs/heads/{branch}", made, "")  # "": it must not exist


def _open(git: _Git, gh: list[str], run: str, branch: str, body: str) -> str:
    """Pushes ``branch`` and opens its PR; returns what gh printed. ``Failed`` with the command that does what was left
    out."""
    push = ["git", "push", "--quiet", "--no-follow-tags", "origin", f"refs/heads/{branch}:refs/heads/{branch}"]
    try:
        owner = _GITHUB.fullmatch(git("config", "--get", "remote.origin.url"))
    except Failed:  # no such remote: the push says so
        owner = None
    create = [*gh, "pr", "create", "--head", f"{owner.group(1)}:{branch}" if owner else branch, "--title", title(run), "--body", body]
    try:
        git(*push[1:])
        return _call(create, root=git.root, environ=git.environ, what="gh pr create")
    except Failed as e:
        # The owner's shell still has what ``here`` leaves out.
        unset = [word for name in ("GH_REPO", "GH_HOST") if name in git.environ for word in ("-u", name)]
        raise Failed(f"the branch {branch} is here, but its PR is not open: {e}. From the repository's root:\n  "
                     f"{shlex.join(push)} && {shlex.join([*(['env', *unset] if unset else []), *create])}") from e


def _send(run_dir: Path, *, root, environ, gh: list[str], pr: int | None, commit: bool) -> None:
    run, branch = run_dir.name, f"bench/results-{run_dir.name}"
    files = _read(run_dir, _names(run_dir) if commit else [REPORT])
    _scan(files, environ)
    if commit:
        entry = _manifest(files[MANIFEST], run)
        try:
            scrub.credential(entry["auth"], environ)  # without it the scan did not know what to look for
        except scrub.ScrubError as e:
            raise Refused(str(e)) from e
        body = text(entry, files[REPORT].decode(errors="replace").split("\n", 1)[0])
        _scan({"the PR's text": body.encode()}, environ)
    if pr is not None:
        try:
            _call([*gh, "pr", "comment", str(pr), "--body-file", "-"], root=root, environ=environ, what="gh",
                  data=files[REPORT])
        except Failed as e:
            print(f"publish: the report was not posted: {e}", file=sys.stderr)
    if not commit:
        return
    git = _Git(root, environ)
    try:
        if git("for-each-ref", f"refs/heads/{branch}"):
            raise Refused(f"the branch {branch} exists")
        _commit(git, run, branch, _base(git, branch), files)
    except Failed as e:
        again = shlex.join(["python3", "bench/publish.py", str(run_dir)])
        raise Failed(f"the results branch was not made: {e}. To try again:\n  {again}") from e
    said = _open(git, gh, run, branch, body).split()
    print(f"results: {said[-1] if said else 'the PR is open'}")


def send(run_dir, *, root, environ, gh: str, pr: int | None = None, commit: bool = True) -> int:
    """The one way out of a run's data; see the module's text. ``commit=False`` sends only the comment. Returns 0, 1 when
    a step after the checks failed, or 2 when nothing was committed. It prints why."""
    try:
        _send(Path(os.path.abspath(run_dir)), root=root, environ=environ, gh=shlex.split(gh), pr=pr, commit=commit)
    except Refused as e:
        print(f"publish: refused: {e}", file=sys.stderr)
        return 2
    except Failed as e:
        print(f"publish: {e}", file=sys.stderr)
        return 1
    return 0


def main(argv=None, *, root: Path = ROOT, environ=None) -> int:
    parser = argparse.ArgumentParser(prog="publish", description=__doc__.split("\n\n")[0])
    parser.add_argument("run", help="the folder of a finished run, in bench/results/")
    parser.add_argument("--gh", default="gh", help="the GitHub CLI command")
    args = parser.parse_args(argv)
    folder = Path(os.path.abspath(args.run))
    why = (f"{folder}: it is a link" if folder.is_symlink() else f"{folder}: no such folder" if not folder.is_dir()
           else None if known_bad.RUN.fullmatch(folder.name) else f"{folder}: its name is not a run folder's")
    if why:
        print(f"publish: refused: {why}", file=sys.stderr)
        return 2
    return send(folder, root=root, environ=os.environ if environ is None else environ, gh=args.gh)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
