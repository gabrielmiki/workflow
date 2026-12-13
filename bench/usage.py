"""What a trial's model calls used: tokens read from Claude Code's session transcripts, priced per
model (WF-126, FR-91-09).

``h cycle`` prints no usage and the harness under test is never modified (NFR-91-04), so the
numbers come from the transcripts Claude Code writes, which carry each API call's ``usage``. The
agent under test writes those files: nothing here trusts them beyond counting, and only numbers
and recognised model names leave this module.

``summarize(texts)`` takes the files' contents and returns ``models`` (per model: ``messages``,
``input``, ``cache_write_5m``, ``cache_write_1h``, ``cache_read``, ``output``), the totals under
the names of Harbor's agent context (``n_input_tokens`` includes the cache, ``n_cache_tokens``
is the cache reads, ``n_output_tokens``, ``cost_usd``), ``cost_missing`` (why there is no cost, or
null) and ``skipped`` (unreadable lines). No usage at all is missing (null), never zero, and one
unpriced model makes the whole cost missing: a partial sum would understate it.

``provider_error(texts)`` says whether the session ended on a failure of the model's provider (WF-102).

``usage_command(folder)`` is the command that reads the transcripts where they are, inside the
container, and ``read_output`` parses what it prints: this module owns both ends of that format,
``{"files": [{"path", "text"}], "skipped_files": [{"path", "why"}]}``. Only regular ``*.jsonl``
files are opened, never a link or a FIFO, under a cap per file and a cap in all; what is left out
is named.

Stdlib only; it imports nothing from ``bench``.
"""

from __future__ import annotations

import json
import re
import shlex

#: USD per million tokens, from https://platform.claude.com/docs/en/about-claude/pricing.
#: ``long``: the rates of a request whose whole prompt (cache included) is over ``above`` tokens.
PRICES_AS_OF = "2026-12-11"
PRICES = {
    "claude-fable-5-2": {"input": 8.00, "cache_write_5m": 10.00, "cache_write_1h": 16.00,
                         "cache_read": 0.20, "output": 40.00},
    "claude-opus-5-5": {"input": 4.00, "cache_write_5m": 5.00, "cache_write_1h": 8.00,
                        "cache_read": 0.20, "output": 20.00},
    "claude-sonnet-5-5": {"input": 2.00, "cache_write_5m": 2.50, "cache_write_1h": 4.00,
                          "cache_read": 0.10, "output": 10.00},
    "claude-haiku-5-5": {"input": 0.10, "cache_write_5m": 0.125, "cache_write_1h": 0.20,
                         "cache_read": 0.01, "output": 0.50,
                         "long": {"above": 100_000, "input": 0.50, "cache_write_5m": 0.625,
                                  "cache_write_1h": 1.00, "cache_read": 0.05, "output": 2.50}},
}

KINDS = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output")
PROMPT = KINDS[:-1]
TOTALS = ("cost_usd", "n_input_tokens", "n_cache_tokens", "n_output_tokens")
OTHER = "other"  # a model name that is not one: counted, never repeated
SYNTHETIC = "<synthetic>"  # Claude Code's own placeholder for a failed API call
_MODEL = re.compile(r"claude-[a-z0-9.-]{1,64}")
_LARGEST = 10**12  # a count past this is not a count, and would overflow the price


PER_FILE = 64 * 1024 * 1024
TOTAL = 256 * 1024 * 1024
# The host's own limits on the reply: the reader runs where the agent has been root.
OUTPUT = 2 * TOTAL  # characters; JSON escapes make the reply longer than the files
NAMED = 100  # skipped files listed, each field cut to SHOWN characters
SHOWN = 300

# Runs in the container as `python3 -I -c`: -I, because the agent can write where it runs.
_READER = '''
import json, os, stat, sys
top, per_file, total = os.path.expanduser(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
files, skipped, used = [], [], 0
for folder, folders, names in os.walk(top):
    folders.sort()
    for name in sorted(names):
        if not name.endswith(".jsonl"):
            continue
        path = os.path.join(folder, name)
        shown, why, data = os.path.relpath(path, top), None, b""
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as f:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    why = "not a regular file"
                else:
                    data = f.read(min(per_file, total - used) + 1)
                    if len(data) > per_file:
                        why = "over the per-file cap"
                    elif used + len(data) > total:
                        why = "over the total cap"
        except OSError:
            why = "a link" if os.path.islink(path) else "unreadable"
        if why:
            skipped.append({"path": shown, "why": why})
        else:
            used += len(data)
            files.append({"path": shown, "text": data.decode("utf-8", "replace")})
os.set_blocking(1, True)  # Claude Code leaves a stdout it shared non-blocking: a long write would fail
sys.stdout.write(json.dumps({"files": files, "skipped_files": skipped}))
'''


def usage_command(folder: str, per_file: int = PER_FILE, total: int = TOTAL) -> str:
    """The shell command that prints the transcripts under ``folder`` (``~`` is the container
    user's home)."""
    return shlex.join(["python3", "-I", "-c", _READER, folder, str(per_file), str(total)])


def read_output(stdout: str) -> tuple[list[str], list[dict]]:
    """``(texts, skipped_files)`` from the command's output; ``ValueError`` when it is not that or is
    over ``OUTPUT``. Past ``NAMED`` skipped files, a last entry says how many more there were."""
    if len(stdout) > OUTPUT:
        raise ValueError("the usage command's output is over the cap")
    try:
        found = json.loads(stdout)
        texts = [f["text"] for f in found["files"]]
        skipped = [{"path": s["path"], "why": s["why"]} for s in found["skipped_files"]]
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise ValueError("not the usage command's output") from exc
    if not all(isinstance(v, str) for v in texts + [v for s in skipped for v in s.values()]):
        raise ValueError("not the usage command's output")
    more = len(skipped) - NAMED
    skipped = [{k: v[:SHOWN] for k, v in s.items()} for s in skipped[:NAMED]]
    if more > 0:
        skipped.append({"path": "", "why": f"{more} more not listed"})
    return texts, skipped


class _Unreadable(ValueError):
    pass


def _count(fields: dict, name: str) -> int:
    value = fields.get(name, 0)
    if type(value) is not int or not 0 <= value <= _LARGEST:  # a bool is not a count
        raise _Unreadable(name)
    return value


def _message(line: str):
    """``(id, model, raw counts)`` of an assistant line, None for any other record."""
    try:
        rec = json.loads(line)
    except (ValueError, RecursionError) as exc:
        raise _Unreadable("not JSON") from exc
    if not isinstance(rec, dict):
        raise _Unreadable("not an object")
    if rec.get("type") != "assistant":
        return None
    message = rec.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("id"), str) or not message["id"]:
        raise _Unreadable("no message.id")
    usage = message.get("usage")
    split = usage.get("cache_creation", {}) if isinstance(usage, dict) else None
    if not isinstance(split, dict):
        raise _Unreadable("no usage")
    counts = {"input": _count(usage, "input_tokens"), "output": _count(usage, "output_tokens"),
              "cache_read": _count(usage, "cache_read_input_tokens"),
              "cache_write": _count(usage, "cache_creation_input_tokens"),
              "cache_write_5m": _count(split, "ephemeral_5m_input_tokens"),
              "cache_write_1h": _count(split, "ephemeral_1h_input_tokens")}
    return message["id"], message.get("model"), counts


#: The HTTP statuses of a provider that refused or failed the call, beside 5xx: the credential, the
#: billing or the rate. Any other status (400, 413) is about what was sent: the agent's own doing.
PROVIDER_STATUS = frozenset({401, 402, 403, 408, 429})


def provider_error(texts) -> bool:
    """Whether the last assistant record of the main session, by time over all the texts, is a call
    the provider failed (``isApiErrorMessage``). With no reply at all there is no status, and Claude
    Code names the failure ``server_error``."""
    last, at = None, ""
    for text in texts:
        for line in text.split("\n"):
            try:
                rec = json.loads(line) if line.strip() else None
            except (ValueError, RecursionError):
                continue
            if not isinstance(rec, dict) or rec.get("type") != "assistant" or rec.get("isSidechain") is True:
                continue
            when = rec.get("timestamp")
            if isinstance(when, str) and when >= at:
                last, at = rec, when
    if last is None or last.get("isApiErrorMessage") is not True:
        return False
    status = last.get("apiErrorStatus")
    if status is None:
        return last.get("error") == "server_error"
    return type(status) is int and (status in PROVIDER_STATUS or 500 <= status < 600)


def _name(model) -> str:
    known = isinstance(model, str) and (model in PRICES or _MODEL.fullmatch(model))
    return model if known else OTHER


def _price(model: str, counts: dict) -> float:
    rates = PRICES[model]
    long = rates.get("long")
    if long and sum(counts[k] for k in PROMPT) > long["above"]:
        rates = long
    return sum(counts[k] * rates[k] for k in KINDS) / 1_000_000


def _read(texts) -> tuple[dict[str, dict], float, int]:
    """``(counts per model, the cost of the priced ones, unreadable lines)``. Claude Code writes a
    message once per content block, and a resumed session may repeat earlier ones: a
    ``message.id`` counts once over all the texts, each field at its largest."""
    messages: dict[str, tuple] = {}
    skipped = 0
    for text in texts:
        for line in text.split("\n"):  # not splitlines(): a JSON string may hold U+2028 as it is
            if not line.strip():
                continue
            try:
                found = _message(line)
            except _Unreadable:
                skipped += 1
                continue
            if found is None or found[1] == SYNTHETIC:
                continue
            mid, model, counts = found
            if mid in messages:
                model, seen = messages[mid]
                counts = {k: max(v, seen[k]) for k, v in counts.items()}
            messages[mid] = (model, counts)

    models: dict[str, dict] = {}
    cost = 0.0
    for model, counts in messages.values():
        if not any(counts.values()):
            continue
        # Writes the split does not cover are priced at the dearer rate: never understated.
        covered = counts["cache_write_5m"] + counts["cache_write_1h"]
        counts["cache_write_1h"] += max(0, counts["cache_write"] - covered)
        name = _name(model)
        entry = models.setdefault(name, {"messages": 0, **dict.fromkeys(KINDS, 0)})
        entry["messages"] += 1
        for k in KINDS:
            entry[k] += counts[k]
        if name in PRICES:
            cost += _price(name, counts)
    return models, cost, skipped


def spent_at_least(texts) -> float:
    """What the models with a price cost: a lower bound, for a cap. A model without one makes
    ``summarize``'s cost missing, and must not switch the cap off with it."""
    return _read(texts)[1]


def summarize(texts) -> dict:
    """See the module docstring."""
    models, cost, skipped = _read(texts)
    result = {"models": models, **dict.fromkeys(TOTALS), "cost_missing": None, "skipped": skipped}
    if not models:
        result["cost_missing"] = "no usage was read"
        return result
    result["n_input_tokens"] = sum(m[k] for m in models.values() for k in PROMPT)
    result["n_cache_tokens"] = sum(m["cache_read"] for m in models.values())
    result["n_output_tokens"] = sum(m["output"] for m in models.values())
    unpriced = sorted(set(models) - set(PRICES))
    if unpriced:
        result["cost_missing"] = "no price for: " + ", ".join(unpriced)
    else:
        result["cost_usd"] = cost
    return result
