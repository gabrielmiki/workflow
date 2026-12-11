"""The credential definitions of the benchmark, and the scrubber of a results folder (NFR-91-02).

Tokens enter a trial only through its environment; nothing written under a run's results may
hold one. ``scrub`` replaces every value of ``SECRET_VARS`` (raw and JSON-escaped) and every match
of ``TOKEN_FORMATS`` with ``REDACTED``, in the contents and in the names of everything under a
folder, and removes every symbolic link there: a kept link is a channel to whatever it points at.

It never writes through a name it did not create: a file is read with ``O_NOFOLLOW`` and replaced
by a new file renamed over it, so a link swapped in during the scrub, or a hard link shared with a
file outside the folder, is never written through. A folder it cannot list, or a file it cannot
read, raises: nothing is skipped. Call it only once every trial's environment has stopped.

Stdlib only, and nothing from ``bench``: the pre-commit scan (NFR-91-09) reuses these definitions.
Not covered (NFR-91-09's scan): encodings other than raw and JSON-escaped (base64, UTF-16), and a
token split across lines.
"""

from __future__ import annotations

import json
import os
import re
import stat
import tempfile
from pathlib import Path

SECRET_VARS = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN")
TOKEN_FORMATS = re.compile(rb"sk-ant-[A-Za-z0-9_-]{20,}")  # API keys and OAuth tokens
REDACTED = b"[REDACTED]"
MIN_SECRET = 8  # a shorter value would be replaced everywhere and corrupt the results


#: The auth mode of a run (FR-91-17) and the one variable that carries its credential (WF-101).
AUTH_VARS = {"subscription": "CLAUDE_CODE_OAUTH_TOKEN", "api-key": "ANTHROPIC_API_KEY"}


class ScrubError(ValueError):
    """A secret that cannot be scrubbed safely, or a credential that is not there."""


def credential(auth: str, environ) -> dict[str, str]:
    """``{variable: value}`` of the credential of auth mode ``auth`` in ``environ``. Raises
    ``ScrubError`` naming the mode or the variable (never a value) when the mode is unknown or the
    variable is unset or blank."""
    if auth not in AUTH_VARS:
        raise ScrubError(f"auth mode {auth!r}: expected one of {', '.join(AUTH_VARS)}")
    name = AUTH_VARS[auth]
    value = str(environ.get(name) or "").strip()
    if not value:
        raise ScrubError(f"auth mode {auth} needs {name}, which is not set")
    return {name: value}


def without_secrets(environ, keep=()) -> dict[str, str]:
    """A copy of ``environ`` without any ``SECRET_VARS`` except those named in ``keep``: the one
    builder of a subprocess environment in the benchmark, so a credential reaches only the
    process that needs it (WF-101 AC-05)."""
    return {k: v for k, v in environ.items() if k not in SECRET_VARS or k in keep}


def secrets(environ) -> list[str]:
    """The values of ``SECRET_VARS`` in ``environ``, stripped, empty ones dropped, longest first.
    Raises ``ScrubError`` naming the variable (never the value) for one shorter than ``MIN_SECRET``."""
    values = set()
    for name in SECRET_VARS:
        value = str(environ.get(name) or "").strip()
        if not value:
            continue
        if len(value) < MIN_SECRET:
            raise ScrubError(f"{name} is shorter than {MIN_SECRET} characters: it cannot be scrubbed "
                             "without corrupting the results")
        values.add(value)
    return sorted(values, key=len, reverse=True)


def _forms(secrets: list[str]) -> list[bytes]:
    """Each secret raw and JSON-escaped, longest first (a value that is a prefix of another
    leaves no tail)."""
    forms = set()
    for s in secrets:
        if s:
            forms.add(s.encode())
            forms.add(json.dumps(s)[1:-1].encode())
    return sorted(forms, key=len, reverse=True)


def redact(data: bytes, secrets: list[str]) -> bytes:
    """``data`` with every form of every secret, and every known token format, replaced."""
    for form in _forms(secrets):
        data = data.replace(form, REDACTED)
    return TOKEN_FORMATS.sub(REDACTED, data)


def _raise(exc: OSError):
    raise exc


def _replace(path: Path, data: bytes, mode: int) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".scrub-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            os.fchmod(f.fileno(), stat.S_IMODE(mode))
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def scrub(folder, secrets: list[str]) -> list[Path]:
    """Remove every link under ``folder``, redact every regular file, then every name; returns the
    paths changed (a renamed entry by its new name). Anything that is neither a folder, a link nor
    a regular file (a FIFO, a socket) is left alone, never opened. Any ``OSError`` propagates, its
    text redacted (a path can hold a secret in a name not renamed yet) and without its filename."""
    try:
        return _scrub(Path(folder), secrets)
    except OSError as exc:
        raise OSError(exc.errno, redact(str(exc).encode(errors="surrogateescape"), secrets)
                      .decode(errors="replace")) from None


def _scrub(folder: Path, secrets: list[str]) -> list[Path]:
    for top, dirs, names in os.walk(folder, followlinks=False, onerror=_raise):
        for name in list(dirs) + names:
            path = Path(top) / name
            if stat.S_ISLNK(os.lstat(path).st_mode):
                path.unlink()
                if name in dirs:
                    dirs.remove(name)  # gone: the walk must not try to list it
    changed = []
    for top, _dirs, names in os.walk(folder, followlinks=False, onerror=_raise):
        for name in names:
            path = Path(top) / name
            seen = os.lstat(path)
            if not stat.S_ISREG(seen.st_mode):
                continue  # a FIFO would block an open; a socket cannot be opened
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as f:
                st = os.fstat(f.fileno())
                if not stat.S_ISREG(st.st_mode) or (st.st_dev, st.st_ino) != (seen.st_dev, seen.st_ino):
                    raise FileNotFoundError(f"an entry under {folder} changed during the scrub")
                data = f.read()
            clean = redact(data, secrets)
            if clean != data:
                _replace(path, clean, st.st_mode)
                changed.append(path)
    for top, dirs, names in os.walk(folder, topdown=False, followlinks=False, onerror=_raise):
        for name in dirs + names:
            clean = os.fsdecode(redact(os.fsencode(name), secrets))
            if clean != name:
                target = Path(top) / clean
                if os.path.lexists(target):
                    raise FileExistsError(f"cannot redact a name under {folder}: {clean} exists")
                os.rename(Path(top) / name, target)
                changed.append(target)
    return changed
