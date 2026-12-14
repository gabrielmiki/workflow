"""The noise floor: how far a version differs from itself, and its store (WF-103, FR-91-11, ADR-0007).

``measure`` takes the records of the base run against itself. A measure's floor is the largest absolute
end of the interval ``compare`` gives for it, so a verdict needs a difference beyond what the same
version showed against itself. It is ``None`` when there is nothing to compare or fewer than two values
on a side (``compare.Row.enough``).

A floor is reused only under the same ``key``: everything that shapes a trial of the base. ``setup``
hashes the benchmark's own code, this file too (it decides what a floor is).

One file per key, ``<base sha7>-<first 12 of the key's sha256>.json``:
``{"key": {…}, "computed_at": "<UTC>", "pairs": <int>, "floor": {<measure>: <number> | null}}``.
``load`` trusts nothing in it, and ``store`` writes no entry that holds a credential. The files are
outside the run folder, so the run's own scrub does not reach them. Some measures are counts the
trial's agent wrote: a floor that looks implausible in a report is removed by deleting its file.

``task_hash`` relies on the folders ``smoke.check`` writes: ``<task>/<check>/<job>/<trial>/result.json``.

Stdlib only, besides the benchmark's own modules.
"""

from __future__ import annotations

import datetime
import errno
import hashlib
import json
import math
import os
import stat
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

from bench import compare, record, scrub

BENCH = Path(__file__).resolve().parent
# They decide which trials run, or act after the last one: not what happens in one.
NOT_SETUP = frozenset({"ab.py", "budget.py", "publish.py", "scan.py"})
DATE = "%Y-%m-%dT%H:%M:%SZ"
MAX_READ = 1024 * 1024  # an entry is a few KB, and so is a smoke trial's result.json
SMOKE_TRIALS = 4  # of one task, in ``smoke.check``: with another number no floor is ever stored

# Why a floor is not stored, in the report's words.
INCOMPLETE = "the floor run is incomplete"
NO_HASH = "a task's hash is not known"
CREDENTIAL = "it holds a credential"
MISMATCH = "its trials do not match the key"
NOT_WRITTEN = "it could not be written"


class Floor(NamedTuple):
    values: dict[str, float | None]  # every name of record.MEASURES, in that order
    pairs: int                       # the (task, repeat) pairs it rests on
    computed_at: str


def setup(folder: Path = BENCH) -> str:
    """One sha256 over the names and bytes of the benchmark's code that can act in a trial."""
    folder = Path(folder)
    digest = hashlib.sha256()
    for path in sorted([*folder.glob("*.py"), *(folder / "harbor_agents").glob("*.py")]):
        name = path.relative_to(folder).as_posix()
        if name not in NOT_SETUP:
            data = path.read_bytes()
            digest.update(f"{name}\0{len(data)}\0".encode() + data)
    return digest.hexdigest()


def task_hash(smoke_folder) -> str | None:
    """The task's hash as all its smoke trials report it; None when one does not, or they differ."""
    paths, found = list(Path(smoke_folder).glob("*/*/*/result.json")), set()
    if len(paths) != SMOKE_TRIALS:
        return None
    for path in paths:
        result, _ = read_object(path)
        value = result.get("task_checksum") if result else None
        if not isinstance(value, str) or not value:
            return None
        found.add(value)
    return found.pop() if len(found) == 1 else None


def key(*, base: str, model: str, harbor_version: str, machine: str, tasks: dict[str, str | None],
        repeats: int, trial_cap: float) -> dict:
    """``base``: its commit. ``tasks``: each task's name and hash."""
    return {"base": base, "model": model, "harbor_version": harbor_version, "machine": machine,
            "tasks": tasks, "repeats": repeats, "trial_cap": trial_cap, "setup": setup()}


def path(folder, key: dict) -> Path:
    digest = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
    return Path(folder) / f"{key['base'][:7]}-{digest[:12]}.json"


def measure(a: list[dict], b: list[dict], computed_at: str) -> Floor:
    """The floor of the base's records against its own. Raises what ``compare.compare`` raises."""
    values = dict.fromkeys(record.MEASURES)
    for row in compare.compare(a, b).rows:
        if row.enough and all(map(math.isfinite, row.ci)):
            values[row.measure] = max(map(abs, row.ci))
    return Floor(values, len(a), computed_at)


def check(key: dict, records: list[dict], secrets: list[str]) -> None:
    """``compare.FingerprintMismatch`` when a trial ran another model or task than the key says: a floor
    says nothing about it. ``records`` are redacted, so the key's values are too; a hash that is not
    known is not compared."""
    def redacted(value):
        return scrub.redact(value.encode(), secrets).decode()

    for r in records:
        got, known = r["fingerprint"], key["tasks"].get(r["task"])
        if got["model"] != redacted(key["model"]):
            raise compare.FingerprintMismatch("model", f"{got['model']} in a trial, {redacted(key['model'])} asked for")
        if known is not None and got["task_hash"] != redacted(known):
            raise compare.FingerprintMismatch("task_hash", f"task {r['task']} changed since the smoke check")


def read_bytes(path: Path, limit: int) -> tuple[bytes | None, str | None]:
    """The bytes of the file at ``path``, or None and why not (None for no file). It follows no link, waits for no
    writer, and takes no file of more than ``limit`` bytes."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except (FileNotFoundError, NotADirectoryError):
        return None, None
    except OSError as e:
        return None, "it is a link" if e.errno == errno.ELOOP else f"it cannot be read ({type(e).__name__})"
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None, "it is not a file"
        with os.fdopen(fd, "rb", closefd=False) as f:
            data = f.read(limit + 1)
    except OSError as e:
        return None, f"it cannot be read ({type(e).__name__})"
    finally:
        os.close(fd)
    return (data, None) if len(data) <= limit else (None, "it is too large")


def as_object(data: bytes) -> tuple[dict | None, str | None]:
    """The JSON object in ``data``, or None and why not."""
    try:
        value = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):  # not UTF-8, not JSON, a number or nesting too large
        return None, "it is not JSON"
    return (value, None) if isinstance(value, dict) else (None, "it is not a JSON object")


def read_object(path: Path) -> tuple[dict | None, str | None]:
    """The JSON object in the file at ``path``, of at most ``MAX_READ`` bytes, or None and why not (None for no file)."""
    data, why = read_bytes(path, MAX_READ)
    return (None, why) if data is None else as_object(data)


def load(folder, key: dict) -> tuple[Floor | None, str | None]:
    """The stored floor of ``key``; or None and why the file there is ignored; or two Nones without one.
    The reason never repeats the file's content."""
    if None in key["tasks"].values():
        return None, None
    entry, why = read_object(path(folder, key))
    if entry is None:
        return None, why
    if entry.get("key") != key:
        return None, "it is not an entry of this key"
    values, pairs, date = entry.get("floor"), entry.get("pairs"), entry.get("computed_at")
    if not isinstance(values, dict) or set(values) != set(record.MEASURES) or not all(map(_is_floor, values.values())):
        return None, "its floor is not one number or null per measure"
    if type(pairs) is not int or pairs < 0:
        return None, "its pairs are not a count"
    if not is_date(date):
        return None, "its date is not a date"
    return Floor({name: values[name] for name in record.MEASURES}, pairs, date), None


def is_date(value) -> bool:
    """Whether ``value`` is a date as ``DATE`` writes it."""
    try:
        return datetime.datetime.strptime(value, DATE).strftime(DATE) == value
    except (TypeError, ValueError):
        return False


def _is_floor(value) -> bool:
    return value is None or (type(value) in (int, float) and 0 <= value <= sys.float_info.max)


def entry(key: dict, floor: Floor) -> bytes:
    """The file of ``floor`` under ``key``."""
    return (json.dumps({"key": key, "computed_at": floor.computed_at, "pairs": floor.pairs, "floor": floor.values},
                       indent=2, allow_nan=False) + "\n").encode()


def store(folder, key: dict, floor: Floor, secrets: list[str], records: list[dict] = ()) -> str | None:
    """Stores ``floor`` under ``key``; returns None, or why it is not stored. ``records``: the trials it
    was computed from."""
    if None in key["tasks"].values():
        return NO_HASH
    data = entry(key, floor)
    if scrub.redact(data, secrets) != data:
        return CREDENTIAL
    try:
        check(key, records, secrets)
        same = setup() == key["setup"]
    except (compare.FingerprintMismatch, OSError):
        return MISMATCH
    if not same:  # the benchmark was edited while the trials ran
        return MISMATCH
    return write(path(folder, key), data)


def write(target: Path, data: bytes) -> str | None:
    """Writes a stored entry; None, or ``NOT_WRITTEN``. The file is a new one renamed over the name, so
    nothing is written through a link and a reader never sees half of it."""
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".entry-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                os.fchmod(f.fileno(), 0o644)
            os.replace(tmp, target)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    except OSError:
        return NOT_WRITTEN
    return None
