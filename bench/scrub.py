"""The credential definitions of the benchmark, and the scrubber of a results folder (NFR-91-02).

Tokens enter a trial only through its environment; nothing written under a run's results may
hold one. ``scrub`` replaces every value of ``SECRET_VARS`` and every match of ``TOKEN_FORMATS``
with ``REDACTED`` in every regular file under a folder, and removes every symbolic link there: a
kept link is a channel to whatever it points at, and a walk that followed one could rewrite a
file outside the folder.

Stdlib only, and nothing from ``bench``: the pre-commit scan (NFR-91-09) reuses these definitions.
"""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

SECRET_VARS = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN")
TOKEN_FORMATS = re.compile(rb"sk-ant-[A-Za-z0-9_-]{20,}")  # API keys and OAuth tokens
REDACTED = b"[REDACTED]"


def secrets(environ) -> list[str]:
    """The values of ``SECRET_VARS`` in ``environ``, stripped, empty ones dropped, longest first."""
    values = {str(environ.get(name) or "").strip() for name in SECRET_VARS}
    return sorted((v for v in values if v), key=len, reverse=True)


def _redact(data: bytes, values: list[bytes]) -> bytes:
    for value in values:  # longest first: a value that is a prefix of another leaves no tail
        data = data.replace(value, REDACTED)
    return TOKEN_FORMATS.sub(REDACTED, data)


def scrub(folder, secrets: list[str]) -> list[Path]:
    """Remove every link under ``folder``, then redact every regular file, read whole; returns
    the files changed. A read-only file is made writable for the rewrite and its mode restored.
    An ``OSError`` propagates: a file that cannot be scrubbed fails the write, never is skipped."""
    folder = Path(folder)
    values = sorted({s.encode() for s in secrets if s}, key=len, reverse=True)
    for top, dirs, names in os.walk(folder, followlinks=False):
        for name in dirs + names:
            path = Path(top) / name
            if stat.S_ISLNK(os.lstat(path).st_mode):
                path.unlink()
    changed = []
    for top, _dirs, names in os.walk(folder, followlinks=False):
        for name in names:
            path = Path(top) / name
            mode = os.lstat(path).st_mode
            if not stat.S_ISREG(mode):
                continue
            data = path.read_bytes()
            clean = _redact(data, values)
            if clean == data:
                continue
            os.chmod(path, stat.S_IMODE(mode) | stat.S_IWUSR)
            path.write_bytes(clean)
            os.chmod(path, stat.S_IMODE(mode))
            changed.append(path)
    return changed
