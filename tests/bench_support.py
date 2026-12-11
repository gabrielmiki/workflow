"""Fixtures shared by the WF-96 tests (bench/compare.py): trial records and record files.

Not a test module (``unittest discover`` collects only ``test*.py``).
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench import compare  # noqa: E402,F401  (re-exported for the tests)

TASKS = ("t1", "t2", "t3", "t4", "t5")
REPEATS = (1, 2, 3)
SHARED = {"model": "model-x", "harbor_version": "0.0-test", "machine": "bench-label-1"}
OMIT = object()  # a measure value that leaves the key out of the record


def record(task, repeat, side, **measures):
    """One trial of version ``side`` ("A" or "B"); a measure set to ``OMIT`` is left out."""
    fingerprint = dict(SHARED, harness_tree=f"tree-{side}", task_hash=f"hash-{task}")
    kept = {k: v for k, v in measures.items() if v is not OMIT}
    return {"task": task, "repeat": repeat, "fingerprint": fingerprint, "measures": kept}


def record_set(side, tasks=TASKS, repeats=REPEATS, **measures):
    """Every task × repeat; a callable measure value is called with (task, repeat)."""
    out = []
    for task in tasks:
        for repeat in repeats:
            values = {k: (v(task, repeat) if callable(v) else v) for k, v in measures.items()}
            out.append(record(task, repeat, side, **values))
    return out


def noisy_cost_sets():
    """AC-03's data: B equals A (1.00) on t1..t4; B's t5 repeats cost 0.00, 1.00 and 8.00."""
    t5 = {1: 0.00, 2: 1.00, 3: 8.00}
    a = record_set("A", cost_usd=1.00)
    b = record_set("B", cost_usd=lambda task, repeat: t5[repeat] if task == "t5" else 1.00)
    return a, b


def write_jsonl(path, records):
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return path


def row(test, comparison, measure):
    """The comparison's row for ``measure``; a missing row fails the test as an assertion."""
    rows = {r.measure: r for r in comparison.rows}
    test.assertIn(measure, rows, f"no row for {measure!r}")
    return rows[measure]
