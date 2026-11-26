"""The only commit path of an armed run: run every check, commit only if all are green.

"When green, make an atomic commit" as a sentence failed repeatedly, each time through a shell
shape the prose had not named (a pipe, a ``;`` chain, a ``for`` loop). While a ticket is armed
the guard refuses a raw ``git commit`` and names this command::

    h commit <ID> [--ac AC-NN] -m '<message>' [--cold] -- <file>…

* **Explicit files only.** No ``-a``/``--all``, no empty list, nothing outside the repo.
* **Only the ticket's own files.** Harness and foundation paths are refused; evidence files
  (``paths.always_allow``: handoffs, retros) ship in the post-merge chore PR, not in a
  feature commit; a file outside ``allowed_paths`` + amendments is refused here rather than
  at G0-scope.
* **Every check runs.** ``gates.light`` then ``gates.typecheck``; return codes accumulate and
  never short-circuit, so one report names every red check. An entry may be a table
  ``{run, when = [globs], cold = "<flag>"}``: it runs only when a listed file matches ``when``,
  and ``--cold`` appends its ``cold`` flag (a cold type-check after a dependency change).
* **Red means no commit, plus one ``gate_failure`` signal per red check**, with its ``cause``
  (``lint``, ``type``, ``secret``…: the entry's ``cause``, else ``lint`` for ``light`` and
  ``type`` for ``typecheck``).
* **Green commits exactly the listed paths** (``git commit --only``).

**It owns the AC attempt counter.** With ``--ac AC-NN`` it first runs the optional
``[gates] fix`` commands (formatters, safe autofixes) on the listed files, ignoring their exit
code because the checks re-check the result. Then it runs that AC's tagged tests (as
``h trace --ac``). **Red tests are one attempt**: the ``ac_iterations`` counter and an
``ac_iteration`` signal with ``cause=test``; at ``[caps] ac_iterations`` it exits **3**, the abort
code. A red check with green tests is a ``commit_refusals`` count, never an attempt: it says
nothing about whether the AC was specified right, which is what the cap exists to detect. An AC
with no tagged test is refused outright: RED is not finished.
"""

from __future__ import annotations

import argparse
import sys

import actrace
import guard
import proc
import signals
import state as state_mod


def refusal(cfg, st: dict | None, files: list[str]) -> str | None:
    if st is None:
        return "no ticket state: run `h state init` first"
    if not files:
        return "no files listed: name every path to commit after `--`"
    scope = [*st.get("allowed_paths", []), *(a["glob"] for a in st.get("amendments", []))]
    for raw in files:
        rel = proc.rel(cfg, raw)
        if rel is None:
            return f"{raw!r} is outside the repository"
        hit = guard.matches_any(rel, cfg.deny_all)
        if hit:
            return f"{rel!r} is a harness or foundation path ({hit!r}); it never goes in a feature commit"
        hit = guard.matches_any(rel, cfg.always_allow)
        if hit:
            return f"{rel!r} is an evidence file ({hit!r}); evidence ships in the post-merge chore PR"
        if not guard.matches_any(rel, scope):
            return f"{rel!r} is outside {st['ticket']} allowed_paths; amend the scope first if an AC needs it"
    return None


EXIT_CAP = 3
DEFAULT_CAUSE = {"light": "lint", "typecheck": "type"}


def _selected(kind: str, gates: dict, files: list[str]):
    for index, entry in enumerate(proc.entries(gates.get(kind), f"gates.{kind}")):
        if entry["when"] and not any(guard.matches_any(f, entry["when"]) for f in files):
            continue
        yield index, entry


def build_checks(cfg, files: list[str], cold: bool) -> list[tuple[str, str, str]]:
    """``(name, command, cause)`` per check, in run order."""
    gates = cfg.raw.get("gates") or {}
    checks = []
    for kind in ("light", "typecheck"):
        for index, entry in _selected(kind, gates, files):
            command = proc.fill(entry["run"], files=proc.quote(files))
            if cold and entry["cold"]:
                command = f"{command} {entry['cold']}"
            checks.append((f"{kind}[{index}]", command, entry["cause"] or DEFAULT_CAUSE[kind]))
    return checks


def build_fixers(cfg, files: list[str]) -> list[tuple[str, str]]:
    """``[gates] fix``: formatters and safe autofixes, run once before the AC's tests."""
    gates = cfg.raw.get("gates") or {}
    return [(f"fix[{i}]", proc.fill(e["run"], files=proc.quote(files))) for i, e in _selected("fix", gates, files)]


def _emit(cfg, kind: str, ticket: str, phase, detail: dict) -> None:
    try:
        signals.emit(cfg, kind, ticket, phase=phase, detail=detail)
    except Exception as exc:  # telemetry never decides the commit
        print(f"h commit: could not record signal ({exc})", file=sys.stderr)


def run_ac_tests(cfg, st: dict, ac: str) -> int | None:
    """Run the AC's tests. ``None`` when green; else the exit code to return."""
    ticket = st["ticket"]
    try:
        result = actrace.evaluate(cfg, ticket, "green", only_ac=ac)
    except actrace.TraceError as exc:
        print(f"h commit: REFUSED: {exc}", file=sys.stderr)
        return 2
    if result["untested"] or result["no_tests"]:
        print(f"h commit: REFUSED: {ac} has no tagged test that runs; finish RED first (/ac-red)",
              file=sys.stderr)
        return 2
    print(proc.report(cfg, f"tests {ac}", result["run_exit"], result.get("run_output", result["run_tail"])))
    if result["ok"]:
        return None
    attempt = state_mod.bump(cfg, ticket, "ac_iterations", key=ac)["counters"]["ac_iterations"][ac]
    cap = cfg.caps["ac_iterations"]
    _emit(cfg, "ac_iteration", ticket, st.get("phase"),
          {"ac": ac, "attempt": attempt, "cause": "test", "failure": result["run_tail"][-proc.DETAIL_CHARS:]})
    if attempt >= cap:
        print(f"h commit: {ac} has used {attempt}/{cap} attempts. ABORT the run (/ticket-run): "
              "the AC was specified or planned wrong, and another attempt will not fix that.", file=sys.stderr)
        return EXIT_CAP
    print(f"h commit: NOT COMMITTED. {ac}'s tests are red (attempt {attempt}/{cap}).", file=sys.stderr)
    return 1


def _staged_removals(cfg, files: list[str]) -> list[str]:
    """The listed files that leave the index: staged as deleted, or tracked and gone from disk."""
    rc, out = proc.git(cfg.root, "diff", "--cached", "--name-only", "--diff-filter=D", "-z", "--", *files)
    staged = set(out.split("\0")) if rc == 0 else set()
    rc, out = proc.git(cfg.root, "ls-files", "--deleted", "-z", "--", *files)
    gone = set(out.split("\0")) if rc == 0 else set()
    return [f for f in files if f in staged or f in gone]


def main(cfg, argv: list[str]) -> int:
    cut = argv.index("--") if "--" in argv else len(argv)
    head, files = argv[:cut], argv[cut + 1 :]
    if any(a in {"-a", "--all"} or (a.startswith("-a") and not a.startswith("--")) for a in head):
        print("h commit: -a/--all is refused; list the files to commit", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(prog="h commit", description="the gated commit")
    parser.add_argument("ticket")
    parser.add_argument("-m", "--message", required=True)
    parser.add_argument("--cold", action="store_true")
    parser.add_argument("--ac", default=None, help="the AC this commit implements: runs its tests first and counts attempts")
    try:
        args = parser.parse_args(head)
    except SystemExit:
        return 2

    try:
        st = state_mod.read(cfg, args.ticket)
    except state_mod.StateError as exc:
        print(f"h commit: REFUSED: {exc}", file=sys.stderr)
        return 2
    reason = refusal(cfg, st, files)
    if reason is not None:
        print(f"h commit: REFUSED: {reason}", file=sys.stderr)
        return 2
    files = [proc.rel(cfg, f) for f in files]
    if args.ac is not None:
        if st.get("loop") == "verify-only":
            print("h commit: REFUSED: --ac on a verify-only ticket; it has no AC tests", file=sys.stderr)
            return 2
        if args.ac not in st.get("acceptance_criteria", []):
            print(f"h commit: REFUSED: {args.ac} is not an AC of {args.ticket}", file=sys.stderr)
            return 2

    # A file leaving the index is not checked or fixed: there is nothing of it to lint.
    removed = set(_staged_removals(cfg, files))
    kept = [f for f in files if f not in removed]
    try:
        checks = build_checks(cfg, kept, args.cold) if kept else []
        fixers = build_fixers(cfg, kept) if args.ac and kept else []
    except ValueError as exc:
        print(f"h commit: invalid gates config: {exc}", file=sys.stderr)
        return 2

    for name, command in fixers:
        rc, _ = proc.sh(command, cfg.root)
        print(f"==> {name}: rc={rc} (ignored: the checks re-check the result)  ({command})")
    if args.ac:
        stop = run_ac_tests(cfg, st, args.ac)
        if stop is not None:
            return stop

    red = []
    for name, command, cause in checks:
        rc, out = proc.sh(command, cfg.root)
        print(proc.report(cfg, name, rc, out, command))
        if rc != 0:
            red.append(name)
            detail = {"check": name, "rc": rc, "cause": cause, "detail": out.strip()[-proc.DETAIL_CHARS:]}
            if args.ac:
                detail["ac"] = args.ac
            _emit(cfg, "gate_failure", args.ticket, st.get("phase"), detail)

    if red and args.ac:
        state_mod.bump(cfg, args.ticket, "commit_refusals", key=args.ac)
    if red:
        print(f"h commit: NOT COMMITTED. Red: {', '.join(red)}. Fix them (a hook that rewrote files "
              "counts as red: review its change), then re-run this command.", file=sys.stderr)
        return 1

    # A removal from the index (`git rm --cached`, or a file deleted from disk) is not staged
    # again: `git add` refuses an ignored file and a missing one. Nor can `commit --only` take
    # it: it reads each path from the working tree, so a file untracked but still on disk would
    # be put back. With a removal listed, the index itself is committed, and only when it holds
    # nothing but the listed files.
    rc, out = proc.git(cfg.root, "add", "--", *kept) if kept else (0, "")
    rc_gone, listed = proc.git(cfg.root, "ls-files", "--deleted", "-z", "--", *files)
    gone = [f for f in files if rc_gone == 0 and f in set(listed.split("\0"))]
    if rc == 0 and gone:  # deleted from disk, still in the index
        rc, out = proc.git(cfg.root, "rm", "-q", "--cached", "--", *gone)
    if rc == 0 and removed:
        rc, staged = proc.git(cfg.root, "diff", "--cached", "--name-only", "-z")
        others = sorted(set(staged.split("\0")) - set(files) - {""}) if rc == 0 else ["(git diff failed)"]
        if others:
            print(f"h commit: REFUSED: the index also holds {', '.join(others[:5])}: a commit with a removal "
                  "takes the whole index. Unstage them (git restore --staged <file>), then re-run.", file=sys.stderr)
            return 2
        rc, out = proc.git(cfg.root, "commit", "-m", args.message)
    elif rc == 0:
        rc, out = proc.git(cfg.root, "commit", "--only", "-m", args.message, "--", *files)
    print(out.rstrip())
    return 0 if rc == 0 else 1
