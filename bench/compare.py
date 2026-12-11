"""Two sets of trial records in, a verdict per measure out (ADR-0007, FR-91-12, FR-91-13).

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
from dataclasses import dataclass, field
from pathlib import Path

ITERATIONS = 2000
LEVEL = 0.95
SEED = "WF-96"  # with the measure's name: the same records give the same report
HIGHER_IS_BETTER = frozenset({"pass", "tests_passed", "completed"})  # every other measure: lower is better
SHARED = ("model", "harbor_version", "machine")  # equal across both sets; harness_tree is what differs


class FingerprintMismatch(Exception):
    """Two result sets whose fingerprints differ in ``field`` are never compared."""

    def __init__(self, field_name: str, detail: str = ""):
        super().__init__(f"fingerprints differ in {field_name}: {detail}")
        self.field = field_name


class InvalidMeasure(ValueError):
    """A measure whose value is neither missing nor a finite number (or a bool)."""


@dataclass(frozen=True)
class Row:
    measure: str
    diff: float | None
    ci: tuple[float, float] | None
    verdict: str
    n: int
    missing: int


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


def _row(a: list[dict], b: list[dict], measure: str, floor: float) -> Row:
    va, vb = _values(a, measure), _values(b, measure)
    tasks = sorted(set(va) & set(vb))
    pairs = [(va[t], vb[t]) for t in tasks]
    n = sum(len(x) + len(y) for x, y in pairs)
    missing = len(a) + len(b) - n
    if not pairs:
        return Row(measure, None, None, "inconclusive", 0, missing)
    diff = _mean([_mean(y) - _mean(x) for x, y in pairs])
    lo, hi = _bootstrap(pairs, measure)
    return Row(measure, diff, (lo, hi), _verdict(lo, hi, floor, measure in HIGHER_IS_BETTER), n, missing)


def _pass_rates(values: list[float] | None) -> tuple[float | None, int | str]:
    """pass@1 (the share of repeats that passed) and pass^3 (all of exactly 3 passed)."""
    if not values:
        return None, "n/a"
    return _mean(values), (int(all(values)) if len(values) == 3 else "n/a")


def _task_passes(a: list[dict], b: list[dict]) -> list[TaskPass]:
    va, vb = _values(a, "pass"), _values(b, "pass")
    return [TaskPass(t, *_pass_rates(va.get(t)), *_pass_rates(vb.get(t)))
            for t in sorted({r["task"] for r in a + b})]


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


def compare(a: list[dict], b: list[dict], noise_floor: dict[str, float] | None = None) -> Comparison:
    """Per measure: the paired per-task difference B − A, its interval and its verdict.

    Raises ``FingerprintMismatch`` when the two sets are not comparable (FR-91-12), and
    ``InvalidMeasure`` for a value that is neither missing nor a finite number.
    """
    _check_fingerprints(a, b)
    floors = noise_floor or {}
    measures = sorted({m for r in a + b for m in r["measures"]})
    shared = {name: str(a[0]["fingerprint"][name]) for name in SHARED} if a else {}
    trees = {f"{side}_tree": str(rs[0]["fingerprint"]["harness_tree"]) for side, rs in (("a", a), ("b", b)) if rs}
    return Comparison(rows=[_row(a, b, m, floors.get(m, 0.0)) for m in measures],
                      tasks=_task_passes(a, b), fingerprint={**shared, **trees})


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
    lines += ["", "| task | A pass@1 | A pass^3 | B pass@1 | B pass^3 |", "|---|---|---|---|---|"]
    lines += [f"| {t.task} | {_num(t.a_pass1)} | {t.a_pass3} | {_num(t.b_pass1)} | {t.b_pass3} |"
              for t in comparison.tasks]
    return "\n".join(lines) + "\n"


def _load(path: str) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="compare.py", description=__doc__.splitlines()[0])
    parser.add_argument("a", help="version A's trial records (JSON Lines)")
    parser.add_argument("b", help="version B's trial records (JSON Lines)")
    parser.add_argument("--noise-floor", help="JSON object, measure → floor; a measure not in it has floor 0")
    parser.add_argument("--out", required=True, help="where to write the Markdown report")
    args = parser.parse_args(argv)
    try:
        floor = json.loads(Path(args.noise_floor).read_text()) if args.noise_floor else None
        comparison = compare(_load(args.a), _load(args.b), floor)
    except (FingerprintMismatch, InvalidMeasure) as e:
        print(f"compare: refused: {e}", file=sys.stderr)
        return 2
    Path(args.out).write_text(render(comparison))
    return 0


if __name__ == "__main__":
    sys.exit(main())
