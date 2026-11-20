"""The only commit path of an armed run: run every check, commit only if all are green.

"When green, make an atomic commit" as a sentence failed repeatedly, each time through a shell
shape the prose had not named (a pipe, a ``;`` chain, a ``for`` loop). While a ticket is armed
the guard refuses a raw ``git commit`` and names this command::

    h commit <ID> -m '<message>' [--cold] -- <file>…

* **Explicit files only.** No ``-a``/``--all``, no empty list, nothing outside the repo.
* **Only the ticket's own files.** Harness and foundation paths are refused; evidence files
  (``paths.always_allow``: handoffs, retros) ship in the post-merge chore PR, not in a
  feature commit; a file outside ``allowed_paths`` + amendments is refused here rather than
  at G0-scope.
* **Every check runs.** ``gates.light`` then ``gates.typecheck``; return codes accumulate and
  never short-circuit, so one report names every red check. An entry may be a table
  ``{run, when = [globs], cold = "<flag>"}``: it runs only when a listed file matches ``when``,
  and ``--cold`` appends its ``cold`` flag (a cold type-check after a dependency change).
* **Red means no commit, plus one ``gate_failure`` signal per red check.**
* **Green commits exactly the listed paths** (``git commit --only``).
"""

from __future__ import annotations

import argparse
import sys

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


def build_checks(cfg, files: list[str], cold: bool) -> list[tuple[str, str]]:
    """``(name, command)`` per check, in run order."""
    gates = cfg.raw.get("gates") or {}
    checks = []
    for kind in ("light", "typecheck"):
        for index, entry in enumerate(proc.entries(gates.get(kind), f"gates.{kind}")):
            if entry["when"] and not any(guard.matches_any(f, entry["when"]) for f in files):
                continue
            command = proc.fill(entry["run"], files=proc.quote(files))
            if cold and entry["cold"]:
                command = f"{command} {entry['cold']}"
            checks.append((f"{kind}[{index}]", command))
    return checks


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

    try:
        checks = build_checks(cfg, files, args.cold)
    except ValueError as exc:
        print(f"h commit: invalid gates config: {exc}", file=sys.stderr)
        return 2

    red = []
    for name, command in checks:
        rc, out = proc.sh(command, cfg.root)
        print(f"==> {name}: rc={rc}  ({command})")
        if rc != 0:
            red.append(name)
            print(out.rstrip()[-2000:])
            try:
                signals.emit(cfg, "gate_failure", args.ticket, phase=st.get("phase"),
                             detail={"check": name, "rc": rc, "detail": out.strip()[-proc.DETAIL_CHARS:]})
            except Exception as exc:  # telemetry never decides the commit
                print(f"h commit: could not record signal ({exc})", file=sys.stderr)

    if red:
        print(f"h commit: NOT COMMITTED. Red: {', '.join(red)}. Fix them (a hook that rewrote files "
              "counts as red: review its change), then re-run this command.", file=sys.stderr)
        return 1

    rc, out = proc.git(cfg.root, "add", "--", *files)
    if rc == 0:
        rc, out = proc.git(cfg.root, "commit", "--only", "-m", args.message, "--", *files)
    print(out.rstrip())
    return 0 if rc == 0 else 1
