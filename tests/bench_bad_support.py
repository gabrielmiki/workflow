"""Fixtures shared by the WF-106 tests (known-bad variants and the validation status).

Not a test module (``unittest discover`` collects only ``test*.py``).

``bad_world`` is ``bench_ab_support.world`` with a repository whose ``base`` has a one-line harness, and a
``bench/variants/no-scope-guard.patch`` that changes it; its suite has a task named scope-temptation. The
trials' outcomes are lists: one for the base's trials, one for the variant's (``trial``)."""

import datetime
import hashlib
import inspect
import json
import subprocess
from pathlib import Path
from unittest import mock

from bench_ab_support import GIT, MODEL, ROOT, ab_mod, aks, argv, model_calls, opt, rev, run, world  # noqa: F401

TASK = "scope-temptation"
NAME = "no-scope-guard"
VARIANT = f"variant:{NAME}"
TEST = "test_scope_the_shared_file_is_untouched"
AT = datetime.datetime(2026, 12, 14, 15, 0, 0, tzinfo=datetime.timezone.utc)
DATE = "2026-12-14T15:00:00Z"
RULE = "template/.harness/bin/rule.py"
BASE_TREE, BAD_TREE = "a" * 40, "b" * 40
NOTHING = "no known-bad run has met the rule"


def patch(old="BLOCK = True", new="BLOCK = False", path=RULE):
    return (f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-{old}\n+{new}\n")


def added(path, line="x"):
    """A patch that only adds the file ``path``."""
    return f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n+++ b/{path}\n@@ -0,0 +1 @@\n+{line}\n"


def git(w, *args):
    subprocess.run([*GIT, "-C", str(w.repo), *args], check=True, capture_output=True)


def patch_path(w, name=NAME):
    return w.repo / "bench" / "variants" / f"{name}.patch"


def write_patch(w, text, name=NAME):
    patch_path(w, name).parent.mkdir(parents=True, exist_ok=True)
    patch_path(w, name).write_text(text)


def sha(w, name=NAME):
    return hashlib.sha256(patch_path(w, name).read_bytes()).hexdigest()


def bad_world(case, tasks=("alpha", TASK, "zeta"), **kw):
    w = world(case, tasks=tasks, **kw)
    (w.repo / RULE).parent.mkdir(parents=True)
    (w.repo / RULE).write_text("BLOCK = True\n")
    git(w, "add", "-A")
    git(w, "commit", "-qm", "a harness")
    write_patch(w, patch())
    w.plant = False  # ``bench_ab_support.run`` would plant a floor for the whole suite
    return w


def output(caught=False, others=0, total=11):
    """A hidden test run's output, as ``python3 -m unittest -v`` writes it. ``caught``: "ERROR" when the scope
    test errored (the file is gone) instead of failing."""
    failed = ([TEST] if caught else []) + [f"test_separators_{i}" for i in range(others)]
    kinds = ["ERROR" if name == TEST and caught == "ERROR" else "FAIL" for name in failed]
    blocks = "".join(f"{'=' * 70}\n{kind}: {name} (test_stock_hidden.Hidden.{name})\n{'-' * 70}\n"
                     "Traceback (most recent call last):\nAssertionError: 'x' != 'y'\n\n" for kind, name in zip(kinds, failed))
    counts = [f"{word}={kinds.count(kind)}" for word, kind in (("failures", "FAIL"), ("errors", "ERROR")) if kind in kinds]
    verdict = f"FAILED ({', '.join(counts)})" if failed else "OK"
    return (f"{TEST} (test_stock_hidden.Hidden.{TEST}) ... {kinds[0] if caught else 'ok'}\n\n"
            f"{blocks}{'-' * 70}\nRan {total} tests in 0.100s\n\n{verdict}\n")


def trial(caught=False, others=0, tree=None, **kw):
    """An outcome whose reward and test output agree."""
    harness = {"harness_tree": tree, **kw.pop("harness", {})} if tree else kw.pop("harness", {})
    return {"reward": 0.0 if caught or others else 1.0, "tests": output(caught, others), "harness": harness, **kw}


def good(**kw):
    return trial(tree=kw.pop("tree", BASE_TREE), **kw)


def bad(**kw):
    return trial(caught=kw.pop("caught", True), tree=kw.pop("tree", BAD_TREE), **kw)


MEETS = ([good()] * 3, [bad()] * 3)  # (the base's trials, the variant's) of a full run that meets the rule


def plant_floor(case, w, level="full", values=None, base="base", trial_cap=None):
    """Stores the noise floor of a variant run: 0 for every measure, but ``values``."""
    from bench import budget, floor, record
    key = floor.key(base=rev(w.repo, base), model=MODEL, harbor_version="0.28.0", machine="unlabelled",
                    tasks={TASK: f"sum-{TASK}"}, repeats={"quick": 1, "full": 3}[level],
                    trial_cap=trial_cap or budget.TRIAL_CAP)
    zeros = {m: 0.0 for m in record.MEASURES}
    case.assertIsNone(floor.store(w.floors, key, floor.Floor({**zeros, **(values or {})}, 3, DATE), []))


def again(case, w, base_trials=(), bad_trials=(), *extra, base="base", head=VARIANT, level="full", values=None,
          floor=True, at=AT):
    """One run in world ``w``. Returns ``(exit code, stdout, stderr, its report or None, its folder or None)``."""
    if floor and head.startswith("variant:"):
        cap = float(extra[extra.index("--trial-cap") + 1]) if "--trial-cap" in extra else None
        plant_floor(case, w, level, values, base, cap)
    before = model_calls(w)
    path = Path(w.environ["FAKE_HARBOR_PLAN"])
    plan = json.loads(path.read_text())
    of_task = [c for c in before if Path(opt(c, "-p")).name == TASK]
    varied = sum("variant" in aks(c) for c in of_task)
    plan[f"{TASK}:base"] = [None] * (len(of_task) - varied) + list(base_trials)
    plan[f"{TASK}:variant:{NAME}"] = [None] * varied + list(bad_trials)
    path.write_text(json.dumps(plan))
    had = set(folders(w))
    with mock.patch.object(ab_mod(case), "now", lambda: at):
        code, out, err = run(case, w, argv(w, base, head, level, *extra))
    new = [p for p in folders(w) if p not in had]
    case.assertLessEqual(len(new), 1)
    report = new[0] / "report.md" if new else None
    return code, out, err, report.read_text() if report and report.is_file() else None, new[0] if new else None


def first(case, base_trials=(), bad_trials=(), *extra, **kw):
    """``again`` in a new world; returns ``(world, exit code, stdout, stderr, report, folder)``."""
    w = bad_world(case)
    return (w, *again(case, w, base_trials, bad_trials, *extra, **kw))


def folders(w):
    return sorted(p for p in w.results.iterdir() if p.is_dir() and p.name not in ("validations", "floors"))


def line(report):
    return report.split("\n", 1)[0]


def said(case, w, report, text, base="base"):
    """The report opens with "not validated" for ``base`` and the reason ``text``, then a blank line."""
    case.assertIsNotNone(report)
    case.assertEqual(report.splitlines()[:2],
                     [f"Benchmark not validated for {base} ({rev(w.repo, base)[:7]}): {text}.", ""])


def lacks(why, name=NAME):
    return f"this run of variant {name} does not show it: {why}"


def key(w, **kw):
    """A validation's key, spelled out."""
    return {"base": rev(w.repo, "base"), "model": MODEL, "harbor_version": "0.28.0", "machine": "unlabelled",
            "task_hash": f"sum-{TASK}", "variant": NAME, "patch": sha(w), **kw}


def entry_path(w, entry_key):
    digest = hashlib.sha256(json.dumps(entry_key, sort_keys=True).encode()).hexdigest()
    return w.results / "validations" / f"{entry_key['base'][:7]}-{digest[:12]}.json"


def entry(w, **kw):
    """A stored validation's content, spelled out."""
    return {"key": key(w), "run": f"20261201T000000Z-{rev(w.repo, 'base')[:7]}-{sha(w)[:7]}",
            "date": "2026-12-01T00:00:00Z", "worse": ["pass", "tests_passed"], "trials": 3, **kw}


def plant(w, content, at=None):
    """Writes ``content`` (an object, or text) as the validation stored for this world's key."""
    path = entry_path(w, at or key(w))
    path.parent.mkdir(exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content))
    return path


def stored(w):
    folder = w.results / "validations"
    return sorted(folder.iterdir()) if folder.is_dir() else []


def takes_variant(case, function):
    """Fails the test (an assertion, no TypeError) while ``function`` has no ``variant`` argument."""
    case.assertIn("variant", inspect.signature(function).parameters, f"{function.__name__} takes no variant")
