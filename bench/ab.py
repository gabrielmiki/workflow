"""The benchmark's one command (WF-101, ADR-0007, FR-91-01): two refs and a level in, a report out.

    python3 bench/ab.py BASE HEAD --level smoke|quick|full [--auth subscription|api-key]
        [--model M] [--trial-cap USD] [--run-cap USD]
        [--pr N] [--local] [--results DIR] [--floors DIR] [--machine LABEL] [--tasks DIR]
        [--harbor CMD] [--docker CMD] [--gh CMD]

Nothing in between waits for a person. In order:
0. **The caps** (FR-91-15): a trial cap over the run cap, or a model with no price, is refused. So is a machine
   without a label (FR-91-22), and a label or another word the run would commit that says who runs it (``scan.py``).
1. **Preflight** (NFR-91-08). Nothing runs before it passes. It checks:
   - the suite;
   - the auth mode's credential, and that every credential variable can be scrubbed;
   - `docker info` and `harbor --version`;
   - both refs;
   - each ref's installer, through a scratch install in a throwaway container of the first
     task's image, with no network (`harness_trial.check_install`, review F-01).

   A failure exits 2 with `ab: refused: <reason>`.
2. **The run folder**, `<results>/<UTC time>-<base sha7>-<head sha7>[-N]/`. Results default to
   `<repo>/bench/results/`, ignored by git: transcripts and logs stay local (NFR-91-03).
3. **Smoke** (`smoke.check` per task, against this checkout). A failure prints its lines and
   exits 1. Level `smoke` stops there.
4. **The noise floor** (FR-91-11, `floor.py`): how far the base differs from itself. A stored one with
   the same key is reused. Otherwise the base runs against itself first: the same tasks, repeats and
   order, the same caps, retries and run cap (`jobs/floor-*`, `floor/<a|b>/`, lines that start with
   `floor `). It is stored in `--floors` (default `<results>/floors/`) before step 5 starts, unless it
   is incomplete or holds a credential. Two sides that cannot be compared exit 2.
5. **The model trials** follow `schedule`, while the run cap has room for one more (`budget.py`).
   - A trial is stopped at the trial cap or its time limit (`harness_trial.py`). It is a result: not
     passed, not completed, with its cost.
   - An infrastructure error (`record.failure`) is retried once, in `<folder>-retry`. The retry
     replaces it when it is a result.
   - Each trial prints one line, `<NN> <a|b> <task> r<k>: ` and `reward <x>`, `no reward`, `capped`
     or `error`.
   - A (task, repeat) left without a result on one side or both is left out of both sides.
6. **The records** (`record.write`, once per side after the last trial; WF-100 FU-2) are compared.
   A fingerprint mismatch, also with the floor's key, exits 2 and writes no report.
7. **The report**, `report.md`: a header line, `compare.render`, the floor, the capped trials, the errors
   and the trials the run cap kept from starting. When it kept any, every verdict is inconclusive.
   Its first line says whether the benchmark is validated for the base (WF-106, ``known_bad.py``).
8. **The scrub** (`scrub.scrub`) runs on the whole run folder on every exit once it exists.
9. **After the scrub:** the report's path is printed, and `publish.send` scans what leaves this machine (NFR-91-09),
   posts the report with `--pr`, and commits the run's data through its own PR, unless `--local` (FR-91-21). What fails
   there is printed, and the exit stays 0. `bench/publish.py` commits the data of a `--local` run later.

The machine's label is `--machine`, else `$BENCH_MACHINE`, else `git config bench.machine` of this repository.

Levels (FR-91-10): quick, the first two tasks in name order with 1 repeat per version; full,
every task with 3 repeats.

HEAD may be ``variant:<name>``, a known-bad variant (``bench/variants/<name>.patch``, WF-106): side ``b``
is then the base with that patch applied. Such a run is of the scope-temptation task only. One that
cannot be used is refused in the preflight.

The credential of the auth mode (FR-91-17) reaches only the model trials' Harbor process, through
its environment and never its argv. Every other subprocess gets none (`scrub.without_secrets`).

An edit here to the call of a model trial (`_trials`) changes the trials and not the floor's key, which
leaves this file out: delete the stored floors after one.

Stdlib only. Harbor runs in its own process.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

if __package__ in (None, ""):  # run as a script: the repository root makes `bench` importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bench import budget, compare, floor, harness_trial, known_bad, publish, record, scan, scrub, smoke, usage  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RESULTS = Path("bench") / "results"  # under the repository root
MODEL = "claude-sonnet-5-5"  # NFR-91-06
LEVELS = {"quick": (2, 1), "full": (None, 3)}  # (tasks, repeats per version); smoke has no trials
VARIANT = "variant:"  # a head that starts with it names a known-bad variant (WF-106)
# The words of a run's data and its PR that no module lists (``_check_words``): of the records, the floor, a validation and
# the report. ``tests/test_bench_commit_ac07.py`` derives them from runs and finds one that is missing.
WORDS = """
a against agent all and at b bad base be bench benchmark better both by cached came can cannot cap capped catch caught changed ci
comparison compared computed cost could counts credential date difference do does each early error errors false fewer fingerprint finishing
floor for from harness has hash hidden holds in incomplete inconclusive input is it its itself json jsonl kept key known left match may
measure measures met missing more n neither no none nor not nothing null of on one or other out output pair pairs patch r1 r2 r3 ran
read readable recorded repeat repeats reported results retried room rule run s same scope setup show shown signal signals spent
started stdout stop store stored task tasks test tests than that the them this time to token too tree trial trials true two txt unknown
validated variant verdict verifier version versions was were which while with worse written
"""
LEFT_OUT = "The other version's trial of the same task and repeat is left out too."
CHECK_TIMEOUT = 120  # seconds for docker info, harbor --version and git config
MAX_LABEL = 40  # characters of a machine's label


class Refused(Exception):
    """The run cannot start (or go on); the message names why, never a credential's value."""


class Ready(NamedTuple):
    base: str
    head: str       # the base's commit when the head is a variant
    tasks: list
    harbor_version: str
    variant: str | None = None
    patch: str | None = None  # the sha256 of the variant's patch, as the preflight read it


def now() -> datetime.datetime:
    """The clock (a seam for the tests)."""
    return datetime.datetime.now(datetime.timezone.utc)


def schedule(tasks, repeats):
    """``[(task, repeat, side)]``: repeat-major, the base (``a``) and head (``b``) trials of each
    (task, repeat) adjacent, and which runs first alternating from one pair to the next."""
    out = []
    pair = 0
    for repeat in range(1, repeats + 1):
        for task in tasks:
            sides = ("a", "b") if pair % 2 == 0 else ("b", "a")
            out += [(task, repeat, side) for side in sides]
            pair += 1
    return out


def _call(argv, environ, what):
    """A host check's process; ``Refused`` naming ``what`` when it cannot run or fails."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=CHECK_TIMEOUT,
                           env=scrub.without_secrets(environ))
    except (OSError, subprocess.SubprocessError) as e:
        raise Refused(f"{what} is not runnable: {e}") from e
    if p.returncode != 0:
        raise Refused(f"{what} failed: exit {p.returncode}")
    return p


def check_caps(args) -> None:
    """``Refused`` when the caps could not hold: no trial fits the run, or the model's cost is not
    known. Smoke runs no model, so nothing is capped there."""
    if args.level == "smoke":
        return
    if args.trial_cap > args.run_cap:
        raise Refused(f"the trial cap (${args.trial_cap:.2f}) is over the run cap (${args.run_cap:.2f}): "
                      "no trial could start")
    if args.model not in usage.PRICES:
        raise Refused(f"model {args.model!r} has no price in bench/usage.py: its cost could not be capped")


def _scanner(environ) -> scan.Scanner:
    try:
        return scan.of(environ)
    except scrub.ScrubError as e:
        raise Refused(str(e)) from e


def _label(args, root, environ) -> str:
    """This machine's label (FR-91-22), or ``Refused`` without repeating one that cannot be used."""
    found = [args.machine, environ.get("BENCH_MACHINE")]
    if not any(label and label.strip() for label in found):
        try:
            p = subprocess.run(["git", "-C", str(root), "config", "--local", "--get", "bench.machine"], capture_output=True,
                               text=True, timeout=CHECK_TIMEOUT, env=publish.here(environ))
            found.append(p.stdout.removesuffix("\n"))  # git's own
        except (OSError, subprocess.SubprocessError):
            pass
    given = next((label for label in found if label and label.strip()), None)
    if given is None:
        raise Refused("this machine has no label, which every run records: choose one that does not say who or where you are, "
                      "then `git config bench.machine <label>` (or BENCH_MACHINE, or --machine)")
    label = given.strip()
    if hits := _scanner(environ).find(label.encode()):
        raise Refused(f"the machine label holds {' and '.join(hits)}: choose another one")
    if len(label) > MAX_LABEL or not given.isprintable():
        raise Refused(f"the machine label is not one line of at most {MAX_LABEL} characters")
    return label


def _run_tasks(args, tasks) -> list:
    """Those of the suite's ``tasks`` whose trials this level and head run (FR-91-10, WF-106)."""
    if args.head.startswith(VARIANT):
        tasks = [t for t in tasks if t.name == known_bad.TASK]
    return tasks[:LEVELS[args.level][0]]


def _check_words(args, environ) -> None:
    """``Refused`` when the run's data would hold what the scan stops, as far as that is known before the trials are paid
    for: what the command line names, and the words of every report. Nothing is committed at smoke or with ``--local``."""
    if args.local or args.level == "smoke":
        return
    scanner, tasks = _scanner(environ), [t.name for t in _run_tasks(args, smoke.tasks(args.tasks))]
    entry = publish.manifest(**{**dict.fromkeys(publish.KEYS, ""), "base": ("", ""), "head": ("", "", None, None),
                                "level": args.level, "model": args.model, "auth": args.auth})
    fixed = [publish.text(entry, ""), json.dumps(entry), *record.MEASURES, *record.ERRORS, WORDS]
    for what, text in (("the base's name", args.base), ("the head's name", args.head), ("a task's name", "\n".join(tasks)),
                       ("every report", "\n".join(fixed))):
        if hits := scanner.find(text.encode()):
            raise Refused(f"{what} holds {' and '.join(hits)}, so this run's data could not be committed: --local runs without "
                          "committing it")


def _variant(args, root) -> tuple[str | None, str | None]:
    """The head's variant and its patch's sha256, or two Nones for a ref (WF-106)."""
    if args.base.startswith(VARIANT):
        raise Refused(f"the base {args.base!r} is a variant: only the head can be one")
    if not args.head.startswith(VARIANT):
        return None, None
    name = args.head[len(VARIANT):]
    try:
        patch = harness_trial.variant_patch(name, root)
    except harness_trial.StepError as e:
        raise Refused(str(e)) from e
    if args.level == "smoke":
        raise Refused(f"variant {name}: level smoke runs no head")
    return name, hashlib.sha256(patch).hexdigest()


def preflight(args, root, environ) -> Ready:
    variant, patch = _variant(args, root)
    tasks = smoke.tasks(args.tasks)
    if not tasks:
        raise Refused(f"suite {args.tasks}: no task")
    if variant is not None:
        tasks = [t for t in tasks if t.name == known_bad.TASK]
        if not tasks:
            raise Refused(f"variant {variant}: suite {args.tasks} has no task {known_bad.TASK}, which it runs on")
    try:
        scrub.secrets(environ)  # every credential variable set must be scrubbable
        scrub.credential(args.auth, environ)
    except scrub.ScrubError as e:
        raise Refused(str(e)) from e
    _call(shlex.split(args.docker) + ["info"], environ, "docker")
    out = _call(shlex.split(args.harbor) + ["--version"], environ, "harbor").stdout.strip()
    version = out.splitlines()[-1].strip() if out else ""
    if not version:
        raise Refused("harbor --version printed nothing")
    shas = []
    for ref, applied in ((args.base, None), (args.head, variant)):
        try:
            sha = harness_trial.resolve(args.base if applied else ref, root, env=environ)
            harness_trial.check_install(sha, root=root, config=tasks[0] / "harness.toml",
                                        image_dir=tasks[0] / "environment", ref=ref,
                                        docker=args.docker, env=environ, variant=applied)
        except harness_trial.StepError as e:
            raise Refused(str(e)) from e
        shas.append(sha)
    return Ready(shas[0], shas[1], tasks, version, variant, patch)


def _run_folder(results: Path, base: str, head: str) -> tuple[Path, datetime.datetime]:
    """The run's folder and its start. ``head``: the head's commit or, for a variant, its patch's hash: a trial's
    container can read the folder's path in ``/proc/self/mountinfo``, so it does not name the variant (WF-106)."""
    started = now()
    name = f"{started.strftime('%Y%m%dT%H%M%SZ')}-{base[:7]}-{head[:7]}"
    results.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        folder = results / (name if n == 1 else f"{name}-{n}")
        try:
            folder.mkdir()
            return folder, started
        except FileExistsError:
            continue
    raise Refused(f"no free run folder name under {results}")


def _section(title: str, lines: list[str], *opening: str) -> str:
    """A section of the report, or nothing without a line."""
    if not lines:
        return ""
    head = "".join(f"{line}\n" for line in opening) + ("\n" if opening else "")
    return f"\n## {title}\n{head}" + "".join(f"- {line}\n" for line in lines)


class Noise(NamedTuple):
    """The base's noise floor in this run."""
    key: dict
    floor: floor.Floor
    how: str        # where it comes from, in the report's words
    outcomes: list  # its trials, none when it was cached


def _noise_section(args, ready, noise) -> str:
    n = noise.floor.pairs
    return (f"\n## Noise floor\n{args.base} ({ready.base[:7]}) against itself: {n} pair{'' if n == 1 else 's'}, "
            f"{noise.how}.\n\n"
            + "".join(f"- {name}: {'n/a' if value is None else format(value, '.2f')}\n"
                      for name, value in noise.floor.values.items()))


def _status(args, ready, root, run_dir, a, b, rows, outcomes, secrets) -> tuple[str, bytes | None]:
    """The report's first line: whether the benchmark is validated for the base (WF-106, FR-91-14). A variant
    run that shows it is stored, and its entry is returned too."""
    folder, task_hash = run_dir.parent / known_bad.FOLDER, floor.task_hash(run_dir / "jobs" / "smoke" / known_bad.TASK)

    def key(variant, patch):
        return known_bad.key(base=ready.base, model=args.model, harbor_version=ready.harbor_version,
                             machine=args.machine, task_hash=task_hash, variant=variant, patch=patch)

    patches = {}
    for name in harness_trial.variants(root):
        try:
            patches[name] = hashlib.sha256(harness_trial.variant_patch(name, root)).hexdigest()
        except harness_trial.StepError:  # a file that is no variant, or one that is gone
            continue
    lacks = None
    if ready.variant is not None:
        folders = [[d for d, _, _ in side] for side in _pairs(outcomes).values()]
        why = known_bad.why_not(a, b, folders, rows, unfinished=any(o.unfinished for o in outcomes),
                                patch_changed=patches.get(ready.variant) != ready.patch)
        if why is None:
            this = known_bad.Validation(ready.variant, known_bad.worse(rows), len(b), run_dir.name,
                                        now().strftime(floor.DATE))
            unstored = known_bad.store(folder, key(ready.variant, ready.patch), this, secrets)
            return (known_bad.status(args.base, ready.base, this, unstored=unstored),
                    known_bad.entry(key(ready.variant, ready.patch), this))
        lacks = (ready.variant, why)
    shown, ignored = known_bad.load(folder, [key(*item) for item in patches.items()])
    for line in ignored:
        print(f"ab: {line}", file=sys.stderr)
    return known_bad.status(args.base, ready.base, shown, lacks), None


def _report(args, ready, root, run_dir, a, b, noise, outcomes, spend, secrets) -> tuple[str, bytes | None]:
    """The report, and the entry of the validation this run showed."""
    unfinished = any(o.unfinished for o in outcomes)
    comparison = compare.compare(a, b, noise.floor.values, unfinished=unfinished)
    status, validation = _status(args, ready, root, run_dir, a, b, comparison.rows, outcomes, secrets)
    text = (f"{status}\n\n"
            f"# Benchmark {args.base} ({ready.base[:7]}) → {args.head} ({ready.head[:7]}): "
            f"level {args.level}, model {args.model}, auth {args.auth}, machine {args.machine}\n")
    if a or b:
        text += "\n" + compare.render(comparison)
    text += _noise_section(args, ready, noise)
    outcomes = noise.outcomes + outcomes
    text += _section("Capped trials", [f"{o.label}: {o.capped}" for o in outcomes if o.capped])
    text += _section("Errors", [f"{o.label}: {o.error}" for o in outcomes if o.error], LEFT_OUT)
    text += _section("Not started: the run cap", [o.label for o in outcomes if not o.started], str(spend), LEFT_OUT)
    return text, validation


def _write_data(args, ready, run_dir, noise, validation, started, ended) -> None:
    """The run's data beside the report and the records (``publish.ALWAYS``). When one cannot be written the report
    stays, and ``publish`` refuses the run for the missing file."""
    entry = publish.manifest(
        run=run_dir.name, base=(args.base, ready.base), head=(args.head, ready.head, ready.variant, ready.patch), level=args.level,
        model=args.model, trial_cap=args.trial_cap, run_cap=args.run_cap, auth=args.auth, harbor_version=ready.harbor_version,
        machine=args.machine, noise_floor=noise.how, started=started.strftime(floor.DATE), ended=ended.strftime(floor.DATE))
    data = {publish.MANIFEST: (json.dumps(entry, indent=2) + "\n").encode(), publish.NOISE: floor.entry(noise.key, noise.floor)}
    if validation is not None:
        data[publish.VALIDATION] = validation
    for name, content in data.items():
        try:
            (run_dir / name).write_bytes(content)
        except OSError as e:
            print(f"ab: {name} could not be written: {type(e).__name__}", file=sys.stderr)


class Outcome(NamedTuple):
    """What became of one scheduled trial."""
    task: Path
    repeat: int
    side: str
    trial_dir: Path | None = None  # the recorded attempt's folder, or None
    capped: str | None = None      # "cost" or "time" when the trial was stopped there
    started: bool = True           # False: the run cap left no room for it
    error: str | None = None       # why it is in no record: the reasons of its attempts
    retried: bool = False          # it ran twice
    run: str = ""                  # "floor " for a trial of the noise floor

    @property
    def label(self) -> str:
        return f"{self.run}{self.task.name} r{self.repeat} {self.side}"

    @property
    def unfinished(self) -> bool:
        """The run cap kept the run from finishing this trial: it never ran, or its retry did not.
        An error alone, retried, leaves nothing unfinished."""
        return not self.started or (self.error is not None and not self.retried)


def _trial(task, repeat, side, attempt, spend) -> Outcome:
    """One scheduled trial: an attempt, and one more when that was an error and the run cap has room
    (FR-91-16). ``attempt(suffix)`` runs Harbor once and returns the trial's folder, or None."""
    folder = attempt("")
    spend.add(record.cost(folder))
    why, retried = record.failure(folder), False
    if why and not spend.fits():
        why += "; not retried: the run cap"
    elif why:
        folder, retried = attempt("-retry"), True
        spend.add(record.cost(folder))
        again = record.failure(folder)
        why = f"{why}; retried: {again}" if again else None
    if why:
        return Outcome(task, repeat, side, error=why, retried=retried)
    return Outcome(task, repeat, side, folder, record.capped(folder), retried=retried)


def _trials(args, tasks, repeats, sha, run_dir, environ, spend, run="", variant=None) -> list[Outcome]:
    """Runs the model trials of ``tasks``, side ``a`` at ``sha["a"]`` and ``b`` at ``sha["b"]``, while
    ``spend`` has room for one more; one outcome per scheduled trial. ``run`` starts their labels.
    ``variant`` is applied to side ``b``'s harness, in its retries too."""
    env = scrub.without_secrets(environ, keep=(scrub.AUTH_VARS[args.auth],))
    outcomes = []
    for n, (task, repeat, side) in enumerate(schedule(tasks, repeats), 1):
        if not spend.fits():  # nor will it for any later one: what is spent only grows
            outcomes.append(Outcome(task, repeat, side, started=False, run=run))
            continue
        reward = None

        def attempt(suffix):
            nonlocal reward
            t = smoke.run_trial(
                task, smoke.HARNESS_AGENT, run_dir / "jobs" / f"{run.replace(' ', '-')}{n:02d}-{side}-{task.name}-r{repeat}{suffix}",
                args.harbor, model=args.model, env=env,
                kwargs={"ref": sha[side], "mode": "model", "auth": args.auth, "cost_cap": spend.trial_cap,
                        "task_dir": str(task.resolve()), **({"variant": variant} if variant and side == "b" else {})})
            reward = t.reward
            return t.trial_dir

        o = _trial(task, repeat, side, attempt, spend)._replace(run=run)
        said = "error" if o.error else "capped" if o.capped else "no reward" if reward is None else f"reward {reward}"
        print(f"{run}{n:02d} {side} {task.name} r{repeat}: {said}", flush=True)
        outcomes.append(o)
    return outcomes


def _pairs(outcomes) -> dict[str, list]:
    """``{side: [(trial folder, task, repeat), …]}`` for ``record.write``, in schedule order. A (task,
    repeat) stays only when both versions have a trial to record."""
    sides = {"a": [], "b": []}
    by_pair: dict[tuple, dict] = {}
    for o in outcomes:
        by_pair.setdefault((o.task, o.repeat), {})[o.side] = o.trial_dir
    for (task, repeat), dirs in by_pair.items():
        if dirs.get("a") and dirs.get("b"):
            for side in ("a", "b"):
                sides[side].append((dirs[side], task, repeat))
    return sides


def _records(args, ready, folder, outcomes, environ) -> tuple[list, list]:
    """Writes both sides' records under ``folder``; returns them as read back, redacted."""
    sides = _pairs(outcomes)
    for side in ("a", "b"):
        record.write(folder / side, sides[side], harbor_version=ready.harbor_version, machine=args.machine,
                     environ=environ)
    return compare.load(folder / "a" / record.RECORDS), compare.load(folder / "b" / record.RECORDS)


def _noise(args, ready, tasks, repeats, run_dir, environ, spend, secrets) -> Noise:
    """The stored floor of this run's key, or one computed now. ``Refused`` when the base's two sides
    cannot be compared."""
    folder = Path(args.floors)
    key = floor.key(base=ready.base, model=args.model, harbor_version=ready.harbor_version, machine=args.machine,
                    tasks={t.name: floor.task_hash(run_dir / "jobs" / "smoke" / t.name) for t in tasks},
                    repeats=repeats, trial_cap=args.trial_cap)
    stored, why = floor.load(folder, key)
    if stored is not None:
        return Noise(key, stored, f"cached, computed {stored.computed_at}", [])
    if why is not None:
        print(f"ab: the stored noise floor {floor.path(folder, key)} is ignored: {why}", file=sys.stderr)
    outcomes = _trials(args, tasks, repeats, {"a": ready.base, "b": ready.base}, run_dir, environ, spend, "floor ")
    a, b = _records(args, ready, run_dir / "floor", outcomes, environ)
    try:
        computed = floor.measure(a, b, now().strftime(floor.DATE))
    except (compare.FingerprintMismatch, ValueError) as e:
        raise Refused(f"the noise floor: {e}") from e
    if any(o.unfinished for o in outcomes) or {r["task"] for r in a} != {t.name for t in tasks}:
        why = floor.INCOMPLETE
    else:
        why = floor.store(folder, key, computed, secrets, a + b)
    if why is None:
        return Noise(key, computed, "computed in this run", outcomes)
    print(f"ab: the noise floor is not stored: {why}", file=sys.stderr)
    return Noise(key, computed, f"computed in this run, not stored: {why}", outcomes)


def main(argv=None, *, root: Path = ROOT, environ=None) -> int:
    import os
    environ = os.environ if environ is None else environ
    parser = argparse.ArgumentParser(prog="ab", description=__doc__.split("\n\n")[0])
    parser.add_argument("base", help="the base ref (version A)")
    parser.add_argument("head", help="the head ref, or variant:<name> (version B)")
    parser.add_argument("--level", required=True, choices=("smoke", "quick", "full"))
    parser.add_argument("--auth", default="subscription", choices=tuple(scrub.AUTH_VARS))
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--trial-cap", type=budget.amount, default=budget.TRIAL_CAP, metavar="USD",
                        help="a trial is stopped at this cost (default: %(default).2f)")
    parser.add_argument("--run-cap", type=budget.amount, metavar="USD",
                        help="no trial starts that could take the run past this cost (default: "
                             + ", ".join(f"{cap:.2f} {level}" for level, cap in budget.RUN_CAPS.items()) + ")")
    parser.add_argument("--pr", type=int, help="post the report as a comment on this PR")
    parser.add_argument("--local", action="store_true", help="do not commit the run's data (bench/publish.py does it later)")
    parser.add_argument("--results", help="the results folder (default: <repo>/bench/results)")
    parser.add_argument("--floors", help="the folder of the stored noise floors (default: <results>/floors)")
    parser.add_argument("--machine", help="the machine label (default: $BENCH_MACHINE, else git config bench.machine)")
    parser.add_argument("--tasks", default=str(ROOT / "bench" / "tasks"), help="the suite folder")
    parser.add_argument("--harbor", default=smoke.HARBOR, help="the Harbor command (split like a shell)")
    parser.add_argument("--docker", default="docker", help="the Docker command")
    parser.add_argument("--gh", default="gh", help="the GitHub CLI command")
    args = parser.parse_args(argv)
    args.run_cap = args.run_cap or budget.RUN_CAPS.get(args.level)
    results = Path(args.results) if args.results else Path(root) / RESULTS
    args.floors = args.floors or results / "floors"

    try:
        check_caps(args)
        args.machine = _label(args, root, environ)
        _check_words(args, environ)
        ready = preflight(args, Path(root), environ)
        secrets = scrub.secrets(environ)
        run_dir, started = _run_folder(results, ready.base, ready.patch or ready.head)
    except Refused as e:
        print(f"ab: refused: {e}", file=sys.stderr)
        return 2

    report = run_dir / publish.REPORT
    code = 0
    try:
        failures = []
        for task in ready.tasks:
            failures += smoke.check(task, run_dir / "jobs" / "smoke", args.harbor, env=environ)
        if failures:
            for line in failures:
                print(line)
            return 1
        if args.level == "smoke":
            print(f"smoke: {len(ready.tasks)} task(s) passed")
            return 0
        spend = budget.Budget(args.trial_cap, args.run_cap)
        tasks, repeats = _run_tasks(args, ready.tasks), LEVELS[args.level][1]
        try:
            noise = _noise(args, ready, tasks, repeats, run_dir, environ, spend, secrets)
            outcomes = _trials(args, tasks, repeats, {"a": ready.base, "b": ready.head}, run_dir, environ, spend,
                               variant=ready.variant)
            a, b = _records(args, ready, run_dir, outcomes, environ)
            try:
                floor.check(noise.key, a + b, secrets)
                ended = now()
                text, validation = _report(args, ready, root, run_dir, a, b, noise, outcomes, spend, secrets)
            except (compare.FingerprintMismatch, ValueError) as e:  # InvalidMeasure
                raise Refused(str(e)) from e
        except Refused as e:
            print(f"ab: refused: {e}", file=sys.stderr)
            code = 2
        else:
            report.write_text(text)
            _write_data(args, ready, run_dir, noise, validation, started, ended)
    finally:
        scrub.scrub(run_dir, secrets)
    if code:
        return code
    print(f"report: {report}")
    if args.pr is not None or not args.local:
        publish.send(run_dir, root=root, environ=environ, gh=args.gh, pr=args.pr, commit=not args.local)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
