"""Fixtures shared by the WF-103 tests (bench/floor.py and the floor run of bench/ab.py).

Not a test module (``unittest discover`` collects only ``test*.py``).

The fake Harbor answers the n-th model call of a world; ``again`` places the answers of a later run
after the calls already made. The order of a quick run over t1 and t2 is t1 a, t1 b, t2 b, t2 a."""

import json
import subprocess
from pathlib import Path

from bench_ab_support import (GIT, ROOT, TIP, ab_mod, argv, floor_module, model_calls, opt, rev, run,  # noqa: F401
                              the_run, world)

QUICK = ["01-a-t1-r1", "02-b-t1-r1", "03-b-t2-r1", "04-a-t2-r1"]
FLOOR = [f"floor-{name}" for name in QUICK]


def floor_mod(case):
    """``bench.floor``, or a test failure (not an import error) while it does not exist."""
    mod = floor_module()
    if mod is None:
        case.fail("bench.floor does not exist")
    return mod


def costs(*values):
    return [{"cost": v} for v in values]


def again(case, w, outcomes=(), *extra, base="base", head=TIP, level="quick", checks=None):
    """One run in world ``w``, with no planted floor. Returns ``(exit code, stdout, stderr, the job
    folders of its model calls)``. ``checks``: more entries of the fake Harbor's plan."""
    floor_mod(case)
    w.plant = False
    before = len(model_calls(w))
    path = Path(w.environ["FAKE_HARBOR_PLAN"])
    plan = {**json.loads(path.read_text()), **(checks or {}), "*:model": [None] * before + list(outcomes)}
    path.write_text(json.dumps(plan))
    code, out, err = run(case, w, argv(w, base, head, level, *extra))
    return code, out, err, jobs(w)[before:]


def jobs(w):
    """The job folder's name of every model call, in order."""
    return [Path(opt(call, "-o")).name for call in model_calls(w)]


def first(case, outcomes=(), *extra, tasks=("t1", "t2"), **kw):
    """``again`` in a new world; returns ``(world, exit code, stdout, stderr, jobs)``."""
    w = world(case, tasks=tasks)
    return (w, *again(case, w, outcomes, *extra, **kw))


def entries(w):
    """The cache files, in name order."""
    return sorted(w.floors.iterdir()) if w.floors.is_dir() else []


def entry(case, w):
    """The one cache file and its content."""
    found = entries(w)
    case.assertEqual(len(found), 1, found)
    return found[0], json.loads(found[0].read_text())


def last_report(w):
    """The newest run's report (two runs in one second share a name, with -2 after it)."""
    runs = sorted((p for p in w.results.iterdir() if p.is_dir()), key=lambda p: p.stat().st_ctime_ns)
    path = runs[-1] / "report.md"
    return path.read_text() if path.is_file() else None


def verdict(case, report, measure):
    rows = [line for line in report.splitlines() if line.startswith(f"| {measure} |")]
    case.assertEqual(len(rows), 1, report)
    return rows[0].split("|")[4].strip()


def floor_line(report):
    """The first line of the report's section on the noise floor."""
    lines = report.splitlines()
    return lines[lines.index("## Noise floor") + 1]


def warnings(err):
    return [line for line in err.splitlines() if "noise floor" in line]


def commit(w, branch):
    """A new commit on ``branch`` of the world's repository, whose harness is the same."""
    git = [*GIT, "-C", str(w.repo)]
    subprocess.run([*git, "switch", "-q", branch], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "more"], check=True)
