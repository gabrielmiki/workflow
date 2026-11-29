"""``h mutant``: show that a pin can fail. Apply a saved break in a throwaway worktree, run the test.

    h mutant <ID> --ac AC-NN --diff <handoff dir>/mutants/<ID>-<AC>-<name>.diff --test <test id>

The proof route ``pin+mutant`` is for an AC no probe reaches: a static pin, or a seam that exists
only in tests. Such a test proves something only if it turns red on a broken variant. The G1
checker has no write tool, so a break made by hand at RED was the implementer's word. This makes
the break repeatable by anyone, the checker included:

1. a detached worktree of ``HEAD`` is created in a temp directory (the ``[worktree] include``
   files, such as env files, are copied in);
2. the test runs there unchanged and must pass (``baseline``);
3. the diff is applied there, and the same test must fail (``mutant``);
4. the worktree is removed. The real checkout is never written.

It prints one JSON object and records it in the ticket state as gate ``mutant:<AC>``. ``result``:

* ``killed``         passed before, failed after (an exit code in ``fail_exit_codes``). Exit 0,
  and the only proof;
* ``survived``       still passing on the broken variant: the pin does not pin it;
* ``baseline_red``   not passing before the break, or it ran no test: no claim;
* ``broken``         the break stopped the test from running at all (any syntax error does that
  to any test, so it is not a kill);
* ``does_not_apply`` the diff is stale against ``HEAD``: save it again;
* ``refused``        the request is outside what this does. Exit 2.

**Refused:** a diff outside ``<the ticket's handoff folder>/mutants/``, and a diff that edits a
test file (``[paths] test_globs``) or a harness, foundation or evidence path. The break belongs in
the code under test: arrange and observe, never force the result.

**Config** (``[mutant]``, all optional): ``run`` is a command with ``{test}`` (default: ``[ac] run``
with ``{files}`` as the test's absolute path in the worktree), run from the worktree root; ``{root}`` is the real checkout, for a
virtualenv or a tool that lives there; ``{ticket}`` is the ticket id, as in ``h trace``. ``fail_exit_codes`` (default ``[1]``) are the codes that mean
"a test failed"; anything else non-zero is ``broken``. ``timeout`` (seconds, default 600).

**Caches.** Both runs get ``PYTHONDONTWRITEBYTECODE=1``: a break that keeps a file's size and
second would otherwise run from the baseline's stale bytecode and "survive". A runner with its own
build cache keyed on modification time needs the same care in ``[mutant] run`` (a clean flag).
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

import gates
import handoff
import proc
import scope
import state as state_mod

TAIL_LINES = 8
#: A one-character break keeps the file's size and modification second, so a bytecode or build
#: cache written by the baseline run can make the mutant run execute the unbroken code and report
#: ``survived``. The baseline must not leave such a cache behind.
NO_CACHE_ENV = {"PYTHONDONTWRITEBYTECODE": "1"}


class Refused(ValueError):
    pass


def settings(cfg) -> dict:
    raw = cfg.raw.get("mutant") or {}
    ac = cfg.raw.get("ac") or {}
    run = raw.get("run") or (ac.get("run", "").replace("{files}", "{test}") if ac.get("run") else "")
    if "{test}" not in run:
        raise Refused("set [mutant] run (a command with {test}) or [ac] run (with {files})")
    codes = raw.get("fail_exit_codes", [1])
    # `[ac] run` gets absolute paths from h trace (its command may `cd` first), so the default does too.
    return {"run": run, "fail": set(codes), "timeout": raw.get("timeout", 600), "absolute": not raw.get("run")}


def touched_files(diff_text: str) -> list[str]:
    """Every path the diff writes, from its ``+++``/``---`` and rename lines."""
    files: set[str] = set()
    for line in diff_text.splitlines():
        for prefix in ("+++ b/", "--- a/", "rename to ", "rename from "):
            if line.startswith(prefix):
                files.add(line[len(prefix):].strip())
    return sorted(files)


def mutants_dir(cfg, st: dict) -> Path:
    path = handoff.path(cfg, st)
    if path is None:
        raise Refused(f"{st['ticket']} has no handoff in its state: the mutants live beside it")
    return handoff.mutants_dir(path)


def check_request(cfg, st: dict, diff_raw: str, test: str) -> tuple[Path, list[str]]:
    diff = Path(diff_raw)
    diff = (diff if diff.is_absolute() else cfg.root / diff).resolve()
    folder = mutants_dir(cfg, st).resolve()
    if folder not in diff.parents:
        raise Refused(f"the diff must be under {folder.relative_to(cfg.root.resolve())}/, got {diff_raw}")
    if diff.suffix != ".diff" or not diff.is_file():
        raise Refused(f"not a .diff file: {diff_raw}")
    files = touched_files(diff.read_text(encoding="utf-8"))
    if not files:
        raise Refused("the diff changes no file")
    for name in files:
        hit = scope.matches_any(name, cfg.deny_all) or scope.matches_any(name, cfg.always_allow)
        if hit:
            raise Refused(f"a mutant never edits a harness, foundation or evidence path: {name} ({hit})")
        if scope.matches_any(name, cfg.raw.get("paths", {}).get("test_globs", [])):
            raise Refused(f"a mutant never edits test code: {name} (break the code under test instead)")
    if not test.strip() or test.startswith("/") or ".." in test or "\n" in test:
        raise Refused(f"--test must be one test id inside the repository, got {test!r}")
    return diff, files


def _no_tests(cfg, rc: int, out: str) -> bool:
    ac = cfg.raw.get("ac") or {}
    return rc in set(ac.get("no_tests_exit_codes", [])) or any(
        re.search(p, out, re.MULTILINE) for p in ac.get("no_tests_patterns", []))


def _run(cfg, conf: dict, worktree: Path, test: str, ticket: str) -> dict:
    target = str(worktree / test) if conf["absolute"] else test
    command = proc.fill(conf["run"], test=shlex.quote(target), root=shlex.quote(str(cfg.root)), ticket=ticket)
    rc, out = proc.sh(command, worktree, timeout=conf["timeout"], env=NO_CACHE_ENV)
    lines = [line for line in out.splitlines() if line.strip()]
    return {"rc": rc, "no_tests": _no_tests(cfg, rc, out), "tail": lines[-TAIL_LINES:]}


def _copy_includes(cfg, worktree: Path) -> None:
    for pattern in (cfg.raw.get("worktree") or {}).get("include", []):
        for src in cfg.root.glob(pattern):
            if src.is_file():
                dest = worktree / src.relative_to(cfg.root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)


def check(cfg, ticket: str, ac: str, diff_raw: str, test: str) -> dict:
    st = state_mod.read(cfg, ticket)
    if st is None:
        raise Refused(f"no state for {ticket}")
    if ac not in st.get("acceptance_criteria", []):
        raise Refused(f"{ac} is not an AC of {ticket}")
    conf = settings(cfg)
    diff, files = check_request(cfg, st, diff_raw, test)
    out = {"ticket": ticket, "ac": ac, "diff": diff.relative_to(cfg.root.resolve()).as_posix(),
           "test": test, "files": files}
    rc, head = proc.git(cfg.root, "rev-parse", "HEAD")
    if rc != 0:
        raise Refused(f"not a git checkout: {head.strip()[-200:]}")
    out["head"] = head.strip()
    with tempfile.TemporaryDirectory(prefix="h-mutant-") as tmp:
        worktree = Path(tmp) / "wt"
        rc, msg = proc.git(cfg.root, "worktree", "add", "--detach", str(worktree), "HEAD")
        if rc != 0:
            raise Refused(f"could not create the worktree: {msg.strip()[-200:]}")
        try:
            _copy_includes(cfg, worktree)
            out["baseline"] = _run(cfg, conf, worktree, test, ticket)
            if out["baseline"]["rc"] != 0 or out["baseline"]["no_tests"]:
                out["result"] = "baseline_red"
                return out
            rc, msg = proc.git(worktree, "apply", "--whitespace=nowarn", str(diff))
            if rc != 0:
                out["result"], out["error"] = "does_not_apply", msg.strip()[-300:]
                return out
            out["mutant"] = _run(cfg, conf, worktree, test, ticket)
            mrc = out["mutant"]["rc"]
            out["result"] = ("survived" if mrc == 0 else
                             "killed" if mrc in conf["fail"] and not out["mutant"]["no_tests"] else "broken")
            return out
        finally:
            proc.git(cfg.root, "worktree", "remove", "--force", str(worktree))
            proc.git(cfg.root, "worktree", "prune")


def main(cfg, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="h mutant", description="show that a pin can fail")
    parser.add_argument("ticket")
    parser.add_argument("--ac", required=True)
    parser.add_argument("--diff", required=True)
    parser.add_argument("--test", required=True)
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        print(json.dumps({"result": "refused", "error": "usage: h mutant <ID> --ac AC-NN --diff D --test T"}))
        return 2
    try:
        result = check(cfg, args.ticket, args.ac, args.diff, args.test)
    except (Refused, state_mod.StateError) as exc:
        print(json.dumps({"result": "refused", "error": str(exc)}, indent=2, sort_keys=True))
        return 2
    try:
        gates.record(cfg, args.ticket, gates.key(gates.MUTANT, args.ac),
                              {"ok": result["result"] == "killed", "result": result["result"],
                               "diff": result["diff"], "test": args.test, "head": result["head"]})
    except state_mod.StateError as exc:
        print(f"h mutant: could not record the gate ({exc})", file=sys.stderr)
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if result["result"] == "killed" else 1
