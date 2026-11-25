"""Gate G0: mechanical AC→test traceability, the loop's cheapest stop condition.

Tests prove an AC by carrying a tag in their source. The tag is a regex in ``ac.tag`` with a
``{ticket}`` placeholder and one capturing group for the AC id, so any language works:
``@ac(T-12:AC-01)`` in a test name, a docstring, a comment or a marker.

It scans the ticket's own test files (``paths.test_globs`` ∩ ``allowed_paths`` + amendments),
cross-references the tags against the declared ACs, runs exactly the tagged files with
``ac.run``, and returns a JSON verdict. Failure modes, all real defects:

* ``untested``: a declared AC with no test carrying its tag;
* ``undeclared``: a tag for an AC the ticket never declared (the suite and the spec drifted);
* a red run, **including "no tests collected"**, which looks green and is exactly the wrong
  answer. It is detected by exit code (``ac.no_tests_exit_codes``, e.g. pytest's 5) or by output
  (``ac.no_tests_patterns``, for runners that exit 0, e.g. ``'no test files'``).

AC ids are unique per ticket, so only ``<ticket>:AC-NN`` tags count. Another ticket's tags in a
shared file are ignored. A bare ``AC-NN`` tag has no owner: it is reported under
``unnamespaced`` as a warning and credited to nobody.

``--expect red`` is the /ac-red exit: every AC tagged, nothing undeclared, and the run red for
a reason other than "nothing collected". ``--ac AC-NN`` narrows both modes to one criterion.

A ``verify-only`` area has no tests to trace: G0 runs that area's ``verify`` commands instead.
"""

from __future__ import annotations

import argparse
import json
import re
import sys

import guard
import proc
import state as state_mod

TAIL_CHARS = 2000


class TraceError(ValueError):
    pass


def tag_regexes(cfg, ticket: str) -> tuple[re.Pattern, re.Pattern | None]:
    """(owned, unnamespaced). ``{{``/``}}`` escape literal braces, as in ``\\d{{2}}``."""
    tag = (cfg.raw.get("ac") or {}).get("tag")
    if not isinstance(tag, str) or "{ticket}" not in tag:
        raise TraceError("ac.tag must be a regex containing {ticket}, e.g. '@ac\\({ticket}:(AC-\\d{{2}})\\)'")
    try:
        owned = re.compile(tag.format(ticket=re.escape(ticket)), re.MULTILINE)
    except (re.error, KeyError, IndexError, ValueError) as exc:
        raise TraceError(f"ac.tag is not a valid pattern: {exc}") from exc
    if owned.groups != 1:
        raise TraceError("ac.tag must have exactly one capturing group: the AC id")
    bare = None
    if "{ticket}:" in tag:
        try:
            bare = re.compile(tag.replace("{ticket}:", "").format(), re.MULTILINE)
        except (re.error, KeyError, IndexError, ValueError):
            bare = None
    return owned, bare


def candidate_files(cfg) -> list[str]:
    """Repo files, gitignore respected when the repo is a git checkout."""
    rc, out = proc.git(cfg.root, "ls-files", "--cached", "--others", "--exclude-standard")
    if rc == 0:
        return sorted({line for line in out.splitlines() if line})
    skip = {".git", "node_modules", ".venv", "venv", "__pycache__", ".harness"}
    files = []
    for path in cfg.root.rglob("*"):
        parts = path.relative_to(cfg.root).parts
        if path.is_file() and not skip.intersection(parts):
            files.append(path.relative_to(cfg.root).as_posix())
    return sorted(files)


def scan(cfg, ticket: str, scope: list[str]) -> tuple[dict[str, list[dict]], list[dict]]:
    """``({AC-NN: [{file, line}]}, unnamespaced)`` over the ticket's own test files."""
    owned, bare = tag_regexes(cfg, ticket)
    test_globs = (cfg.raw.get("paths") or {}).get("test_globs") or []
    if not test_globs:
        raise TraceError("paths.test_globs is empty: G0 cannot find any test file")
    found: dict[str, list[dict]] = {}
    unnamespaced: list[dict] = []
    for rel in candidate_files(cfg):
        if not guard.matches_any(rel, test_globs) or not guard.matches_any(rel, scope):
            continue
        try:
            text = (cfg.root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for match in owned.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            found.setdefault(match.group(1), []).append({"file": rel, "line": line})
        if bare is not None:
            for match in bare.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                unnamespaced.append({"ac": match.group(1), "file": rel, "line": line})
    return found, unnamespaced


def run_tagged(cfg, ticket: str, files: list[str]) -> tuple[int | None, bool, str]:
    """``(rc, no_tests, output)``. No files to run is "no tests", never green."""
    if not files:
        return None, True, "no AC-tagged test files to run"
    command = (cfg.raw.get("ac") or {}).get("run")
    if not isinstance(command, str) or "{files}" not in command:
        raise TraceError("ac.run must be a command containing {files}")
    abs_files = [cfg.root / f for f in sorted(set(files))]
    rc, out = proc.sh(proc.fill(command, files=proc.quote(abs_files), ticket=ticket), cfg.root)
    ac = cfg.raw.get("ac") or {}
    no_tests = rc in set(ac.get("no_tests_exit_codes", [])) or any(
        re.search(pattern, out, re.MULTILINE) for pattern in ac.get("no_tests_patterns", [])
    )
    return rc, no_tests, out


def run_verify(cfg, area: str) -> dict:
    commands = proc.entries((cfg.areas.get(area) or {}).get("verify"), f"areas.{area}.verify")
    results, ok = [], True
    for entry in commands:
        rc, out = proc.sh(entry["run"], cfg.root)
        results.append({"run": entry["run"], "rc": rc, "tail": out.strip()[-TAIL_CHARS:]})
        ok = ok and rc == 0
    return {"ok": ok and bool(commands), "mode": "verify-only", "verify": results}


def evaluate(cfg, ticket: str, expect: str = "green", only_ac: str | None = None) -> dict:
    st = state_mod.read(cfg, ticket)
    if st is None:
        raise TraceError(f"no state for {ticket}: run `h state init` first")
    gate = ("RED" if expect == "red" else "G0") + (f":{only_ac}" if only_ac else "")

    if st.get("loop") == "verify-only":
        if expect == "red":
            raise TraceError(f"{ticket} is verify-only: it has no RED step")
        return {"gate": gate, "ticket": ticket, **run_verify(cfg, st.get("area", ""))}

    declared = list(st.get("acceptance_criteria", []))
    if only_ac is not None:
        if only_ac not in declared:
            raise TraceError(f"{only_ac} is not declared for {ticket} (declared: {declared})")
        declared = [only_ac]
    scope = [*st.get("allowed_paths", []), *(a["glob"] for a in st.get("amendments", []))]
    found, unnamespaced = scan(cfg, ticket, scope)

    untested = [ac for ac in declared if ac not in found]
    undeclared = [ac for ac in sorted(found) if ac not in st.get("acceptance_criteria", [])]
    files = [entry["file"] for ac in declared for entry in found.get(ac, [])]
    rc, no_tests, output = run_tagged(cfg, ticket, files)
    tail = output.strip()[-TAIL_CHARS:]

    if expect == "red":
        ok = not untested and not undeclared and rc not in (0, None) and not no_tests
    else:
        ok = not untested and not undeclared and rc == 0 and not no_tests
    return {
        "ok": ok,
        "gate": gate,
        "mode": "tdd",
        "expect": expect,
        "ticket": ticket,
        "declared": declared,
        "untested": untested,
        "undeclared": undeclared,
        "run_exit": rc,
        "no_tests": no_tests,
        "run_tail": tail,
        "run_output": output,
        "ac_map": {ac: found.get(ac, []) for ac in sorted(set(declared) | set(found))},
        "unnamespaced": unnamespaced,  # warning only, never affects ok
    }


def main(cfg, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="h trace", description="G0: AC→test traceability")
    parser.add_argument("ticket", nargs="?")
    parser.add_argument("--expect", choices=("green", "red"), default="green")
    parser.add_argument("--ac", dest="only_ac", default=None)
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2
    ticket = args.ticket or state_mod.active_ticket(cfg)
    try:
        if not ticket:
            raise TraceError("no ticket given and no active ticket")
        result = evaluate(cfg, ticket, args.expect, args.only_ac)
        state_mod.record_gate(cfg, ticket, result["gate"], {"ok": result["ok"]})
        output = result.pop("run_output", None)
        if output is not None and result.get("run_exit") is not None:
            # The full run goes to a log; the JSON keeps the failure lines and the tail.
            summary = proc.report(cfg, result["gate"], result["run_exit"], output)
            result["run_log"] = summary.splitlines()[0].split("full log: ")[-1]
            result["run_tail"] = "\n".join(summary.splitlines()[1:])
    except (TraceError, state_mod.StateError, ValueError) as exc:
        print(json.dumps({"ok": False, "gate": "G0", "error": str(exc)}))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1
