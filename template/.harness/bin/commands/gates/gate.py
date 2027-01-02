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
ticket's tests. Its directories: for each area a changed file belongs to, every directory its
``test_dirs`` entries match, plus ``[gates] area_always``. A glob entry (``src/*/tests``) keeps only
the matches whose parent contains a changed file (a change in ``src/billing/x.py`` selects
``src/billing/tests``); an entry with no glob character (``tests/storage``) is the area's own test
folder, selected whenever the area is touched. They fill ``{area_dirs}`` as absolute paths, so the
command may ``cd`` first. A ``verify-only`` area has no G0b. The G0b record keeps ``selected`` (how
many directories) and ``dirs``; with none selected, G0b passes and says so.

Exit 0 green, 1 red, 2 usage or config error.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from core.rules import gates
from core.tools import globs
from core.tools import proc
from core.rules import production
from core.records import runs
from commands.gates import scopecheck
from core.records import signals
from core.records import state as state_mod

SCOPES = ("g0b", "full", "security", "prepare")
RECORD = {"g0b": gates.G0B, "full": gates.G2, "security": gates.SECURITY, "prepare": gates.G1_PREPARE}
TAIL = 2000
GLOB_CHARS = "*?["  # a test_dirs entry without one names the area's own test folder
SELFTEST_ENV = "HARNESS_SELFTEST"


def selftest_command() -> str:
    """The harness's own tests, run by the same interpreter and entry point as this gate."""
    return proc.quote([sys.executable, Path(__file__).resolve().parents[2] / "h", "selftest", "-q"])


def _selftest_on(section: dict) -> bool:
    value = section.get("selftest", True)
    if not isinstance(value, bool):
        raise ValueError("[gates] selftest must be true or false")
    return value and not os.environ.get(SELFTEST_ENV)


def _area_of(cfg, path: str) -> str | None:
    for name, area in cfg.areas.items():
        if globs.matches_any(path, area.get("paths", [])):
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
            own = not any(ch in pattern for ch in GLOB_CHARS)
            for candidate in cfg.root.glob(pattern):
                if not candidate.is_dir():
                    continue
                rel = candidate.relative_to(cfg.root).as_posix()
                parent = candidate.parent.relative_to(cfg.root).as_posix()
                prefix = "" if parent == "." else parent + "/"
                if own or any(f.startswith(prefix) for f in files):
                    dirs.add(rel)
    section = cfg.raw.get("gates") or {}
    for extra in section.get("area_always", []):
        if (cfg.root / extra).is_dir():
            dirs.add(extra.rstrip("/"))
        else:
            notes.append(f"area_always: {extra} does not exist")
    return sorted(dirs), notes


#: The cause a red check is filed under when its entry names none (``{run, cause}``). The
#: scanners have none: their output is evidence, never a ``gate_failure``.
DEFAULT_CAUSE = {"g0b": "test", "selftest": "test", "full": "test", "prepare": "runtime"}


def entries(raw, where: str) -> list[dict]:
    """Normalise a configured command list: each entry is a string or ``{run, when, cold, cause}``.

    The shape of every list of checks in the config: ``[gates]`` (``light``, ``typecheck``, ``fix``,
    ``area``, ``full``, ``security``), ``[runtime] up`` / ``prepare`` and ``[areas.<name>] verify``.
    Raises ``ValueError`` naming ``where`` on any other shape. ``h commit`` and G0 read it here.
    """
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        raise ValueError(f"{where} must be a command string or a list")
    out = []
    for item in raw:
        if isinstance(item, str):
            out.append({"run": item, "when": [], "cold": "", "cause": ""})
        elif isinstance(item, dict) and isinstance(item.get("run"), str):
            out.append({"run": item["run"], "when": list(item.get("when", [])), "cold": item.get("cold", ""),
                        "cause": item.get("cause", "")})
        else:
            raise ValueError(f"{where}: each entry is a string or a table with 'run'")
    return out


def commands(cfg, scope: str, ticket: str, base: str | None, *,
             selection: tuple[list[str], list[str]] | None = None) -> tuple[list[tuple[str, str, str]], list[str]]:
    """``(name, command, cause)`` per check of ``scope``, in run order, and notes to print.

    For G0b, ``selection`` is a ready ``area_dirs`` result; without it the changed files pick it."""
    section = cfg.raw.get("gates") or {}
    if scope == "g0b":
        template = section.get("area")
        if not template:
            return [], ["[gates] area is not configured"]
        dirs, notes = _g0b_selection(cfg, base) if selection is None else selection
        if not dirs:
            return [], notes + ["no test directory selected"]
        absolute = proc.quote(cfg.root / d for d in dirs)
        out = []
        for index, entry in enumerate(entries(template, "gates.area")):
            out.append((f"area[{index}]", proc.fill(entry["run"], area_dirs=absolute, ticket=ticket),
                        entry["cause"] or DEFAULT_CAUSE["g0b"]))
        return out, notes + [f"dirs: {' '.join(dirs)}"]
    if scope == "prepare":
        runtime = cfg.raw.get("runtime") or {}
        out = []
        for key in ("up", "prepare"):
            for i, e in enumerate(entries(runtime.get(key), f"runtime.{key}")):
                out.append((f"{key}[{i}]", proc.fill(e["run"], ticket=ticket), e["cause"] or DEFAULT_CAUSE["prepare"]))
        return out, ([] if out else ["[runtime] up and prepare are not configured"])
    key = "full" if scope == "full" else "security"
    listed = entries(section.get(key), f"gates.{key}")
    if not listed:
        return [], [f"[gates] {key} is not configured"]
    checks = [(f"{key}[{i}]", proc.fill(e["run"], ticket=ticket), e["cause"] or DEFAULT_CAUSE.get(key, ""))
              for i, e in enumerate(listed)]
    if key == "full" and _selftest_on(section):
        checks.insert(0, ("selftest", selftest_command(), DEFAULT_CAUSE["selftest"]))
    return checks, []


def _g0b_selection(cfg, base: str | None) -> tuple[list[str], list[str]]:
    return area_dirs(cfg, scopecheck.changed_files(cfg, base or proc.default_base(cfg)))


def _require_earlier_gates(cfg, st: dict, ticket: str, base: str | None) -> None:
    """G2 runs on a green base: every gate before it green and newer than the last production commit."""
    try:
        since = production.last_commit(cfg, proc.commits(cfg.root, base or proc.default_base(cfg)))
    except proc.GitError as exc:
        raise ValueError(f"G2 cannot check the gates before it: {exc}") from None
    missing = [(g, detail) for g in gates.prerequisites(cfg, st, gates.G2)
               for _, detail in gates.problems(st, g, since)]
    if missing:
        first = missing[0][0]
        raise ValueError("G2 runs only on a green base: " + "; ".join(d for _, d in missing)
                         + f". Run {gates.RUN[first].replace('<ID>', ticket)} first (cheapest first)")


#: A run this long leaves a ``gate_run`` signal, so a scorecard can tell a gate from an
#: unexplained silence. Shorter runs (one test file, a linter) explain no silence.
GATE_RUN_MINUTES = 10


def record_slow_run(cfg, run) -> None:
    """A finished ``runs.running`` of :data:`GATE_RUN_MINUTES` or more under an armed ticket
    leaves a ``gate_run`` signal. Telemetry: it never changes a run's outcome and never raises."""
    if run.minutes is None or run.minutes < GATE_RUN_MINUTES:
        return
    try:
        ticket = state_mod.active_ticket(cfg)
        if ticket:
            signals.emit(cfg, "gate_run", ticket, detail={
                "name": run.name, "rc": run.rc, "minutes": run.minutes,
                "started": run.started.isoformat(timespec="seconds")})
    except Exception:  # noqa: S110 — telemetry never decides a gate
        pass


def run_checks(cfg, ticket: str, phase: str | None, checks, *, marker: str, source: str,
               check_prefix: str = "", extra: dict | None = None) -> list[str]:
    """Run each ``(name, command, cause)`` from the repo root and return the red names, in order.

    Every check runs, even after a red one. Each runs under a ``runs.running`` marker named
    ``<marker>:<name>`` (the fleet reads it; a slow one leaves a ``gate_run``), prints
    ``runs.report``, and a red one emits a
    ``gate_failure`` ``{check: <check_prefix><name>, rc, cause, detail, **extra}`` as ``source``.
    """
    red = []
    for name, command, cause in checks:
        with runs.running(cfg, f"{marker}:{name}") as run:
            rc, out = proc.sh(command, cfg.root)
            run.rc = rc
        record_slow_run(cfg, run)
        print(runs.report(cfg, name, rc, out, command))
        if rc != 0:
            red.append(name)
            detail = {"check": f"{check_prefix}{name}", "rc": rc, "cause": cause,
                      "detail": out.strip()[-proc.DETAIL_CHARS:], **(extra or {})}
            signals.emit_or_warn(cfg, source, "gate_failure", ticket, phase, detail)
    return red


def _run_scanners(cfg, checks) -> list[str]:
    """The security scanners: their output is evidence for security-reviewer, printed whole
    (its tail), never summarised and never a ``gate_failure``."""
    red = []
    for name, command, _ in checks:
        with runs.running(cfg, f"security:{name}") as run:
            rc, out = proc.sh(command, cfg.root)
            run.rc = rc
        record_slow_run(cfg, run)
        print(f"==> {name}: rc={rc}  ({command})")
        if out.strip():
            print(out.rstrip()[-TAIL:])
        if rc != 0:
            red.append(name)
    return red


def run(cfg, scope: str, ticket: str, base: str | None = None) -> dict:
    st = state_mod.read(cfg, ticket)
    if st is None:
        raise ValueError(f"no state for {ticket}: arm it with `h state init` first")
    if scope == "full":
        _require_earlier_gates(cfg, st, ticket, base)
    selection = None
    if scope == "g0b" and (cfg.raw.get("gates") or {}).get("area"):
        selection = _g0b_selection(cfg, base)
    picked = {} if selection is None else {"selected": len(selection[0]), "dirs": selection[0]}
    checks, notes = commands(cfg, scope, ticket, base, selection=selection)
    for note in notes:
        print(f"  note {note}")
    if not checks:
        configured = not any("not configured" in n for n in notes)
        if scope == "full" and not configured:
            raise ValueError("[gates] full is required: it is the gate CI runs")
        label = {"security": "no scanner configured", "prepare": "nothing to prepare"}.get(scope, "nothing to run")
        if picked:
            label = f"selected 0 test directories, {label}"
        print(f"==> {RECORD[scope]}: {label}")
        result = {"ok": True, "ran": [], "note": label, **picked}
        state_mod.record_gate(cfg, ticket, RECORD[scope], result)
        return result
    if scope == "security":
        red = _run_scanners(cfg, checks)
    else:
        red = run_checks(cfg, ticket, st.get("phase"), checks, marker=scope, source="h gate",
                         check_prefix=f"{scope}:")
    result = {"ok": not red, "ran": [n for n, *_ in checks], "red": red, **picked}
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
