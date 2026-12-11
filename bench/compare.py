"""Two sets of trial records in, a verdict per measure out (ADR-0007, FR-91-12, FR-91-13).

A record is one trial, one JSON object per line:
``{"task", "repeat", "fingerprint": {"model", "harness_tree", "task_hash", "harbor_version",
"machine"}, "measures": {<name>: <number or bool>}}``. A measure absent or ``null`` is missing,
never zero. This module owns the format; the record builder (WF-100) writes to it.

Self-contained and stdlib-only, so it runs as ``python3 bench/compare.py`` and as ``bench.compare``.
"""

from __future__ import annotations

import random
import sys
from dataclasses import dataclass, field

ITERATIONS = 2000
LEVEL = 0.95
SEED = "WF-96"  # with the measure's name: the same records give the same report


class FingerprintMismatch(Exception):
    """Two result sets whose fingerprints differ in ``field`` are never compared."""

    def __init__(self, field_name: str, detail: str = ""):
        super().__init__(f"fingerprints differ in {field_name}: {detail}")
        self.field = field_name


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


def _values(records: list[dict], measure: str) -> dict[str, list[float]]:
    """Per task, the measure's values in repeat order; a missing value is left out."""
    out: dict[str, list[float]] = {}
    for r in sorted(records, key=lambda r: (r["task"], r["repeat"])):
        value = r["measures"].get(measure)
        if value is not None:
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


def _verdict(lo: float, hi: float, floor: float) -> str:
    """Better or worse beyond the floor, no difference within it (inclusive), else inconclusive."""
    if lo > floor or hi < -floor:
        return "better" if hi < -floor else "worse"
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
    return Row(measure, diff, (lo, hi), _verdict(lo, hi, floor), n, missing)


def compare(a: list[dict], b: list[dict], noise_floor: dict[str, float] | None = None) -> Comparison:
    """Per measure: the paired per-task difference B − A, its interval and its verdict."""
    floors = noise_floor or {}
    measures = sorted({m for r in a + b for m in r["measures"]})
    return Comparison(rows=[_row(a, b, m, floors.get(m, 0.0)) for m in measures])


def render(comparison: Comparison) -> str:
    return ""


def main(argv: list[str] | None = None) -> int:
    return 0


if __name__ == "__main__":
    sys.exit(main())
