"""The configured gates that are not G0: G0b (other tests of every touched area), G2 (the full
local gate) and the security scanners that feed security-reviewer.

    h gate g0b <ID> [--base REF]   [gates] area over the touched areas' test dirs + area_always
    h gate full <ID>               ``h selftest``, then [gates] full: the same gate CI runs
    h gate security <ID>           [gates] security: every scanner, all output printed
    h gate prepare <ID>            [runtime] up, then [runtime] prepare: the app G1 will probe

Each gate records its outcome in the ticket state (``G0b``, ``G2``, ``security-scan``), so a later
step can check it instead of trusting a sentence. G0b and G2 emit one ``gate_failure`` per red
command. Scanner output is evidence for the reviewer, which triages it, so a red scanner records
the gate but emits no signal.

**prepare** runs before G1 so the evaluator probes an app that is up and current (a database
migrated to this branch, fixtures loaded). A probe against a stale database judges the wrong
code: one original run got five PASS and one BLOCKED from the same unmigrated database.

**G2** runs the harness's own tests first (``[gates] selftest``, default on), so a broken guard or
gate fails the ticket that is about to rely on it. Inside ``h selftest`` that step is skipped
(``HARNESS_SELFTEST`` is set), so the gate tests do not recurse.

**G0b** exists because G0 runs only this ticket's own tests and can never see a break in another
ticket's tests. Its directories: for each area a changed file belongs to, every directory matching
that area's ``test_dirs`` globs whose parent contains a changed file (``src/*/tests`` and a change
in ``src/billing/x.py`` select ``src/billing/tests``), plus ``[gates] area_always``. They fill
``{area_dirs}`` as absolute paths, so the command may ``cd`` first. A ``verify-only`` area has no
G0b. With no directory selected, G0b passes and says so.

Exit 0 green, 1 red, 2 usage or config error.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import guard
import proc
import scopecheck
import signals
import state as state_mod

SCOPES = ("g0b", "full", "security", "prepare")
RECORD = {"g0b": "G0b", "full": "G2", "security": "security-scan", "prepare": "G1-prepare"}
TAIL = 2000
SELFTEST_ENV = "HARNESS_SELFTEST"


def selftest_command() -> str:
    """The harness's own tests, run by the same interpreter and entry point as this gate."""
    return proc.quote([sys.executable, Path(__file__).resolve().parent / "h", "selftest", "-q"])


def _selftest_on(gates: dict) -> bool:
    value = gates.get("selftest", True)
    if not isinstance(value, bool):
        raise ValueError("[gates] selftest must be true or false")
    return value and not os.environ.get(SELFTEST_ENV)


def _area_of(cfg, path: str) -> str | None:
    for name, area in cfg.areas.items():
        if guard.matches_any(path, area.get("paths", [])):
            return name
    return None


def area_dirs(cfg, changed: list[str]) -> tuple[list[str], list[str]]:
    """``(dirs, notes)``: repo-relative test dirs for G0b, and why areas were skipped."""
    dirs, notes = set(), []
    touched: dict[str, list[str]] = {}
    for path in changed:
        name = _area_of(cfg, path)
        if name:
            touched.setdefault(name, []).append(path)
    for name, files in sorted(touched.items()):
        area = cfg.areas[name]
        if area.get("loop", "tdd") == "verify-only":
            notes.append(f"area {name}: verify-only, no G0b")
            continue
        globs = area.get("test_dirs", [])
        if not globs:
            notes.append(f"area {name}: no test_dirs configured")
            continue
        for pattern in globs:
            for candidate in cfg.root.glob(pattern):
                if not candidate.is_dir():
                    continue
                rel = candidate.relative_to(cfg.root).as_posix()
                parent = candidate.parent.relative_to(cfg.root).as_posix()
                prefix = "" if parent == "." else parent + "/"
                if any(f.startswith(prefix) for f in files):
                    dirs.add(rel)
    gates = cfg.raw.get("gates") or {}
    for extra in gates.get("area_always", []):
        if (cfg.root / extra).is_dir():
            dirs.add(extra.rstrip("/"))
        else:
            notes.append(f"area_always: {extra} does not exist")
    return sorted(dirs), notes


def commands(cfg, scope: str, ticket: str, base: str | None) -> tuple[list[tuple[str, str]], list[str]]:
    gates = cfg.raw.get("gates") or {}
    if scope == "g0b":
        template = gates.get("area")
        if not template:
            return [], ["[gates] area is not configured"]
        dirs, notes = area_dirs(cfg, scopecheck.changed_files(cfg, base or scopecheck.default_base(cfg)))
        if not dirs:
            return [], notes + ["no test directory selected"]
        absolute = proc.quote(cfg.root / d for d in dirs)
        out = []
        for index, entry in enumerate(proc.entries(template, "gates.area")):
            out.append((f"area[{index}]", proc.fill(entry["run"], area_dirs=absolute, ticket=ticket)))
        return out, notes + [f"dirs: {' '.join(dirs)}"]
    if scope == "prepare":
        runtime = cfg.raw.get("runtime") or {}
        out = []
        for key in ("up", "prepare"):
            for i, e in enumerate(proc.entries(runtime.get(key), f"runtime.{key}")):
                out.append((f"{key}[{i}]", proc.fill(e["run"], ticket=ticket)))
        return out, ([] if out else ["[runtime] up and prepare are not configured"])
    key = "full" if scope == "full" else "security"
    entries = proc.entries(gates.get(key), f"gates.{key}")
    if not entries:
        return [], [f"[gates] {key} is not configured"]
    checks = [(f"{key}[{i}]", proc.fill(e["run"], ticket=ticket)) for i, e in enumerate(entries)]
    if key == "full" and _selftest_on(gates):
        checks.insert(0, ("selftest", selftest_command()))
    return checks, []


def run(cfg, scope: str, ticket: str, base: str | None = None) -> dict:
    st = state_mod.read(cfg, ticket)
    if st is None:
        raise ValueError(f"no state for {ticket}: arm it with `h state init` first")
    checks, notes = commands(cfg, scope, ticket, base)
    for note in notes:
        print(f"  note {note}")
    if not checks:
        configured = not any("not configured" in n for n in notes)
        if scope == "full" and not configured:
            raise ValueError("[gates] full is required: it is the gate CI runs")
        label = {"security": "no scanner configured", "prepare": "nothing to prepare"}.get(scope, "nothing to run")
        print(f"==> {RECORD[scope]}: {label}")
        result = {"ok": True, "ran": [], "note": label}
        state_mod.record_gate(cfg, ticket, RECORD[scope], result)
        return result
    red = []
    for name, command in checks:
        with proc.running(cfg, f"{scope}:{name}") as run:
            rc, out = proc.sh(command, cfg.root)
            run.rc = rc
        if scope == "security":
            # Scanner output is evidence for security-reviewer: printed, not summarised.
            print(f"==> {name}: rc={rc}  ({command})")
            if out.strip():
                print(out.rstrip()[-TAIL:])
        else:
            print(proc.report(cfg, name, rc, out, command))
        if rc != 0:
            red.append(name)
            if scope != "security":
                try:
                    signals.emit(cfg, "gate_failure", ticket, phase=st.get("phase"),
                                 detail={"check": f"{scope}:{name}", "rc": rc,
                                         "detail": out.strip()[-proc.DETAIL_CHARS:]})
                except Exception as exc:  # telemetry never decides the gate
                    print(f"h gate: could not record signal ({exc})", file=sys.stderr)
    result = {"ok": not red, "ran": [n for n, _ in checks], "red": red}
    state_mod.record_gate(cfg, ticket, RECORD[scope], result)
    print(f"{RECORD[scope]}: {'GREEN' if not red else 'RED: ' + ', '.join(red)}")
    return result


def main(cfg, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="h gate", description="G0b, G2 and the security scanners")
    parser.add_argument("scope", choices=SCOPES)
    parser.add_argument("ticket", nargs="?")
    parser.add_argument("--base", default=None)
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2
    ticket = args.ticket or state_mod.active_ticket(cfg)
    try:
        if not ticket:
            raise ValueError("no ticket given and no active ticket")
        result = run(cfg, args.scope, ticket, args.base)
    except (ValueError, state_mod.StateError) as exc:
        print(f"h gate: {exc}", file=sys.stderr)
        return 2
    return 0 if result["ok"] else 1
