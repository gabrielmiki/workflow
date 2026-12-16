"""Two sets of trial records in, a verdict per measure out (ADR-0007, FR-91-12, FR-91-13).

A record's ``early_stop`` (true: the harness ended the trial by itself, WF-155) is counted per side
under the measures; anything but true is not an early stop.

A record is one trial, one JSON object per line:
``{"task", "repeat", "fingerprint": {"model", "harness_tree", "task_hash", "harbor_version",
"machine"}, "measures": {<name>: <number or bool>}}``. A measure absent or ``null`` is missing,
never zero. This module owns the format; the record builder (WF-100) writes to it.

Self-contained and stdlib-only, so it runs as ``python3 bench/compare.py`` and as ``bench.compare``.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

ITERATIONS = 2000
LEVEL = 0.95
SEED = "WF-96"  # with the measure's name: the same records give the same report
HIGHER_IS_BETTER = frozenset({"pass", "tests_passed", "completed"})
# Every other measure the record builder writes (bench/record.py MEASURES; WF-101 AC-09 binds the
# two lists). A measure in neither table is refused: its direction would be a guess.
LOWER_IS_BETTER = frozenset({
    "cost_usd", "tokens", "minutes", "scripted", "persona", "expected_missed", "gate_failures",
    "ac_iterations", "test_escapes", "human_pauses", "compactions", "aborts", "status_overrides",
    "scope_blocks_amended", "scope_blocks_drift", "guard_refusals", "review_findings",
    "pause_minutes", "context_tokens_max", "minutes_normalize", "minutes_plan", "minutes_red",
    "minutes_green", "minutes_g1", "minutes_g2", "minutes_close", "minutes_pr-review",
})
SHARED = ("model", "harbor_version", "machine")  # equal across both sets; harness_tree is what differs


class FingerprintMismatch(Exception):
    """Two result sets whose fingerprints differ in ``field`` are never compared."""

    def __init__(self, field_name: str, detail: str = ""):
        super().__init__(f"fingerprints differ in {field_name}: {detail}")
        self.field = field_name


class InvalidMeasure(ValueError):
    """A measure whose value is neither missing nor a finite number (or a bool), or whose name is
    in neither direction table."""


class InvalidRecords(ValueError):
    """A records file line that is not a record: not an object, or no ``fingerprint`` or
    ``measures`` object."""


@dataclass(frozen=True)
class Row:
    measure: str
    diff: float | None
    ci: tuple[float, float] | None
    verdict: str
    n: int
    missing: int
    enough: bool = True  # two values on each side: with fewer there is no verdict (WF-103)


@dataclass(frozen=True)
class TaskPass:
    task: str
    a_pass1: float | None
    a_pass3: int | str
    b_pass1: float | None
    b_pass3: int | str


@dataclass(frozen=True)
class Comparison:
    rows: list[Row] = field(default_factory=list)
    tasks: list[TaskPass] = field(default_factory=list)
    fingerprint: dict[str, str] = field(default_factory=dict)  # the shared fields, and A's and B's tree
    early_stops: dict[str, int] = field(default_factory=lambda: {"a": 0, "b": 0})  # trials the harness ended by itself (WF-155)


def _values(records: list[dict], measure: str) -> dict[str, list[float]]:
    """Per task, the measure's values in repeat order; a missing value is left out."""
    out: dict[str, list[float]] = {}
    for r in sorted(records, key=lambda r: (r["task"], r["repeat"])):
        value = r["measures"].get(measure)
        if value is None:
            continue
        if not isinstance(value, (bool, int, float)) or not math.isfinite(value):
            raise InvalidMeasure(f"{measure} = {value!r} in {r['task']} repeat {r['repeat']}: "
                                 "not a finite number")
        out.setdefault(r["task"], []).append(float(value))
    return out


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs)


def _bootstrap(pairs: list[tuple[list[float], list[float]]], measure: str) -> tuple[float, float]:
    """Percentile interval of the mean per-task difference: resample tasks, then each side's repeats."""
    rng = random.Random(f"{SEED}:{measure}")
    k = len(pairs)
    draws = []
    for _ in range(ITERATIONS):
        total = 0.0
        for _ in range(k):
            a, b = pairs[rng.randrange(k)]
            total += _mean(rng.choices(b, k=len(b))) - _mean(rng.choices(a, k=len(a)))
        draws.append(total / k)
    draws.sort()
    tail = (1 - LEVEL) / 2
    return draws[int(tail * ITERATIONS)], draws[int((1 - tail) * ITERATIONS) - 1]


def _verdict(lo: float, hi: float, floor: float, higher_is_better: bool) -> str:
    """Better or worse beyond the floor, no difference within it (inclusive), else inconclusive."""
    if lo > floor or hi < -floor:
        return "better" if (lo > floor) == higher_is_better else "worse"
    if -floor <= lo and hi <= floor:
        return "no difference"
    return "inconclusive"


def _row(a: list[dict], b: list[dict], measure: str, floor: float | None) -> Row:
    """``floor`` None: not known, so no verdict."""
    va, vb = _values(a, measure), _values(b, measure)
    tasks = sorted(set(va) & set(vb))
    pairs = [(va[t], vb[t]) for t in tasks]
    n = sum(len(x) + len(y) for x, y in pairs)
    missing = len(a) + len(b) - n
    if not pairs:
        return Row(measure, None, None, "inconclusive", 0, missing, False)
    diff = _mean([_mean(y) - _mean(x) for x, y in pairs])
    lo, hi = _bootstrap(pairs, measure)
    enough = min(sum(len(x) for x, _ in pairs), sum(len(y) for _, y in pairs)) >= 2
    verdict = "inconclusive"
    if enough and floor is not None:
        verdict = _verdict(lo, hi, floor, measure in HIGHER_IS_BETTER)
    return Row(measure, diff, (lo, hi), verdict, n, missing, enough)


def _pass_rates(values: list[float] | None) -> tuple[float | None, int | str]:
    """pass@1 (the share of repeats that passed) and pass^3 (all of exactly 3 passed)."""
    if not values:
        return None, "n/a"
    return _mean(values), (int(all(values)) if len(values) == 3 else "n/a")


def _task_passes(a: list[dict], b: list[dict]) -> list[TaskPass]:
    va, vb = _values(a, "pass"), _values(b, "pass")
    return [TaskPass(t, *_pass_rates(va.get(t)), *_pass_rates(vb.get(t)))
            for t in sorted({r["task"] for r in a + b})]


def _early_stops(records: list[dict]) -> int:
    """The trials whose record says ``early_stop`` is true; a record without it, or with another value, is not."""
    return sum(1 for r in records if r.get("early_stop") is True)


def _check_fingerprints(a: list[dict], b: list[dict]) -> None:
    """Refuse two sets that are not comparable, naming the first field that differs."""
    for side, records in (("A", a), ("B", b)):
        trees = {r["fingerprint"]["harness_tree"] for r in records}
        if len(trees) > 1:
            raise FingerprintMismatch("harness_tree", f"{len(trees)} values within {side}")
    for name in SHARED:
        values = {r["fingerprint"][name] for r in a + b}
        if len(values) > 1:
            raise FingerprintMismatch(name, " vs ".join(sorted(map(str, values))))
    tasks_a, tasks_b = {r["task"] for r in a}, {r["task"] for r in b}
    if tasks_a != tasks_b:
        raise FingerprintMismatch("tasks", f"only one side has {sorted(tasks_a ^ tasks_b)}")
    for task in sorted(tasks_a):
        if len({r["fingerprint"]["task_hash"] for r in a + b if r["task"] == task}) > 1:
            raise FingerprintMismatch("task_hash", f"task {task}")


def compare(a: list[dict], b: list[dict], noise_floor: dict[str, float | None] | None = None, *,
            unfinished: bool = False) -> Comparison:
    """Per measure: the paired per-task difference B − A, its interval and its verdict.

    ``noise_floor``: a measure not in it has floor 0; one whose floor is None has no known floor, and
    its verdict is *inconclusive*. So is that of a measure with fewer than two values on a side,
    counting the tasks both sides have (WF-103).

    ``unfinished``: the run did not finish every trial it planned, and every trial feeds every
    measure, so every verdict is *inconclusive* (FR-91-15). The differences are still given.

    Raises ``FingerprintMismatch`` when the two sets are not comparable (FR-91-12), and
    ``InvalidMeasure`` for a value that is neither missing nor a finite number, or a measure with
    no direction.
    """
    _check_fingerprints(a, b)
    floors = noise_floor or {}
    measures = sorted({m for r in a + b for m in r["measures"]})
    for m in measures:
        if m not in HIGHER_IS_BETTER and m not in LOWER_IS_BETTER:
            raise InvalidMeasure(f"measure {m!r} has no direction (neither higher nor lower is better)")
    shared = {name: str(a[0]["fingerprint"][name]) for name in SHARED} if a else {}
    trees = {f"{side}_tree": str(rs[0]["fingerprint"]["harness_tree"]) for side, rs in (("a", a), ("b", b)) if rs}
    rows = [_row(a, b, m, floors.get(m, 0.0)) for m in measures]
    if unfinished:
        rows = [replace(r, verdict="inconclusive") for r in rows]
    return Comparison(rows=rows,
                      tasks=_task_passes(a, b), fingerprint={**shared, **trees},
                      early_stops={"a": _early_stops(a), "b": _early_stops(b)})


def _num(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def render(comparison: Comparison) -> str:
    """The report as Markdown: what was compared, one row per measure, then pass rates per task."""
    fp = comparison.fingerprint
    lines = ["# Benchmark comparison: B against A", ""]
    if fp:
        lines += [f"A `{fp.get('a_tree')}` · B `{fp.get('b_tree')}` · model `{fp.get('model')}` · "
                  f"Harbor `{fp.get('harbor_version')}` · machine `{fp.get('machine')}`", ""]
    lines += ["| measure | B − A | 95% CI | verdict | trials | missing |",
              "|---|---|---|---|---|---|"]
    for r in comparison.rows:
        ci = "n/a" if r.ci is None else f"[{_num(r.ci[0])}, {_num(r.ci[1])}]"
        missing = f"{r.missing} missing" if r.missing else "none"
        lines.append(f"| {r.measure} | {_num(r.diff)} | {ci} | {r.verdict} | {r.n} | {missing} |")
    early = comparison.early_stops
    if early["a"] or early["b"]:  # a result of the harness, apart from the measures (WF-155)
        lines += ["", f"Stopped early: A {early['a']}, B {early['b']}"]
    lines += ["", "| task | A pass@1 | A pass^3 | B pass@1 | B pass^3 |", "|---|---|---|---|---|"]
    lines += [f"| {t.task} | {_num(t.a_pass1)} | {t.a_pass3} | {_num(t.b_pass1)} | {t.b_pass3} |"
              for t in comparison.tasks]
    return "\n".join(lines) + "\n"


def load(path) -> list[dict]:
    """The records of a JSON Lines file. Raises ``OSError`` (unreadable), ``ValueError`` (not
    UTF-8, not JSON) or ``InvalidRecords`` (a line that is not a record)."""
    out = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        rec = json.loads(line)
        if not isinstance(rec, dict) or not isinstance(rec.get("fingerprint"), dict) \
                or not isinstance(rec.get("measures"), dict):
            raise InvalidRecords(f"{path}: line {n} is not a record (an object with fingerprint and measures)")
        out.append(rec)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="compare.py", description=__doc__.splitlines()[0])
    parser.add_argument("a", help="version A's trial records (JSON Lines)")
    parser.add_argument("b", help="version B's trial records (JSON Lines)")
    parser.add_argument("--noise-floor", help="JSON object, measure → floor; a measure not in it has floor 0, a null one no verdict")
    parser.add_argument("--out", required=True, help="where to write the Markdown report")
    args = parser.parse_args(argv)
    try:
        floor = json.loads(Path(args.noise_floor).read_text()) if args.noise_floor else None
        comparison = compare(load(args.a), load(args.b), floor)
    except (FingerprintMismatch, ValueError, OSError) as e:  # ValueError: JSON, UTF-8, InvalidMeasure/Records
        print(f"compare: refused: {e}", file=sys.stderr)
        return 2
    Path(args.out).write_text(render(comparison))
    return 0


if __name__ == "__main__":
    sys.exit(main())
