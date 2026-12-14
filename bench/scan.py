"""What must not be in a run's committed data (WF-110, NFR-91-09): the scan's one question, "is it in these bytes?".

``of(environ).find(data)`` names the kinds of hit in ``data``:
- a token value: one of ``scrub.secrets(environ)``;
- a token format: ``scrub.TOKEN_FORMATS``, and those of OpenAI, GitHub and AWS, and a private key's header;
- the home path, the username and the host name of ``identity(environ)``.

Each is looked for in the bytes as they are, with JSON's escapes undone (a string in a string too), with percent-encoding
and a terminal's colours undone, and without NUL bytes, which is how UTF-16 writes ASCII. All but the two names are also looked for in every base64 run, and split:
spaces and line breaks, escaped ones too, may stand between any two characters. They are not taken out first, so
what stands before and after a hit is judged on the text as it is.

A name, and the end of the home path, must not touch an ASCII letter or digit: ``/home/al`` is not in ``/home/alice``.
Limits: a token changed since the run is found only by its format, and one written in a form not named here (hex, say),
or in more than six JSON strings one in another, is not found. A short ``sk-ant-`` followed by plain words is a false alarm, and so is a home path cut in two by a line break.

Stdlib, and ``bench.scrub``, which owns the credential definitions. It knows nothing of files or of the run.
"""

from __future__ import annotations

import base64
import os
import pwd
import re
import socket
import urllib.parse
from typing import NamedTuple

from bench import scrub

VALUE, FORMAT, HOME, USER, HOST = "a token value", "a token format", "the home path", "the username", "the host name"

_GAP = rb"\s*"  # an escaped one is a real one once the escapes are undone
_ALNUM = rb"[A-Za-z0-9]"


def _split(prefix: bytes, chars: bytes, count: int) -> bytes:
    """A pattern: ``prefix`` and ``count`` of ``chars``, with gaps allowed anywhere inside."""
    return _GAP.join(re.escape(bytes([c])) for c in prefix) + rb"(?:" + _GAP + chars + rb"){%d}" % count


_WORD, _ID = rb"[A-Za-z0-9_-]", rb"[A-Za-z0-9_]"
_FORMATS = re.compile(
    _split(b"sk-ant-", _WORD, 20) + rb"|" + _split(b"-----BEGIN", b"", 0) + rb"[A-Z\s]{0,60}?"
    + _split(b"PRIVATEKEY-----", b"", 0) + rb"|(?<!" + _ALNUM + rb")(?:" + b"|".join([
        *(_split(p, _WORD, 20) for p in (b"sk-proj-", b"sk-svcacct-", b"sk-admin-")),
        _split(b"sk-", _ALNUM, 40),
        *(_split(p, _ALNUM, 36) for p in (b"ghp_", b"gho_", b"ghu_", b"ghs_", b"ghr_")),
        _split(b"github_pat_", _ID, 22),
        *(_split(p, rb"[A-Z0-9]", 16) for p in (b"AKIA", b"ASIA")),
    ]) + rb")")
_BASE64 = re.compile(rb"[A-Za-z0-9+/_-](?:\s*[A-Za-z0-9+/_-])+")  # a short home path is a short run
_COLOUR = re.compile(rb"\x1b\[[0-9;?]*[A-Za-z]")
_DEPTH = 6  # of JSON strings in JSON strings: each one doubles the backslashes
_ESCAPE = re.compile(rb"\\(?:u([0-9a-fA-F]{4})|(.))", re.S)
_CONTROL = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}


class Identity(NamedTuple):
    """Who runs the benchmark, and where: what must not be published."""
    homes: tuple[str, ...]
    users: tuple[str, ...]
    hosts: tuple[str, ...]


def identity(environ) -> Identity:
    """Of this process's account and machine, and of ``environ``'s ``HOME``, ``USER`` and ``LOGNAME``. A home that
    is the root folder and a host called ``localhost`` say nothing, and are in any text: they are left out."""
    try:
        account = pwd.getpwuid(os.getuid())
        homes, users = [account.pw_dir], [account.pw_name]
    except KeyError:  # a container's numeric user
        homes, users = [], []
    homes.append(environ.get("HOME") or "")
    users += [environ.get("USER") or "", environ.get("LOGNAME") or ""]
    host = socket.gethostname()
    short = host.split(".")[0]
    hosts = [] if short.lower() == "localhost" else [host, short]
    return Identity(*(tuple(dict.fromkeys(v for v in values if v))
                      for values in ([h.rstrip("/") for h in homes], users, hosts)))


def _unescape(data: bytes) -> bytes:
    def plain(m):
        if m.group(1):
            return chr(int(m.group(1), 16)).encode("utf-8", "surrogatepass")
        return _CONTROL.get(m.group(2), m.group(2))
    return _ESCAPE.sub(plain, data)


def _texts(data: bytes) -> list[bytes]:
    """``data``, and with its JSON escapes undone up to ``_DEPTH`` times; each also with percent-encoding and colours undone,
    and without NUL bytes."""
    found = [data]
    while len(found) <= _DEPTH and b"\\" in found[-1]:
        found.append(_unescape(found[-1]))
    plain = [_COLOUR.sub(b" ", urllib.parse.unquote_to_bytes(text) if b"%" in text else text) for text in found]
    return list(dict.fromkeys(found + [text.replace(b"\0", b"") for text in found + plain]))


def _decoded(text: bytes):
    """What the base64 runs of ``text`` hold, at each of the four places a run can start, without NUL bytes."""
    for m in _BASE64.finditer(text):
        run = re.sub(rb"\s", b"", m.group()).translate(bytes.maketrans(b"-_", b"+/"))
        for start in range(4):
            part = run[start:]
            if len(part) % 4 == 1:
                part = part[:-1]
            yield base64.b64decode(part + b"=" * (-len(part) % 4)).replace(b"\0", b"")


class Scanner:
    def __init__(self, secrets: list[str], identity: Identity):
        def split(values, end=b""):
            return [_GAP.join(re.escape(bytes([c])) for c in v.encode()) + end for v in values]

        def words(values):
            return [rb"(?<!" + _ALNUM + rb")" + re.escape(v.encode()) + rb"(?!" + _ALNUM + rb")" for v in values]

        def pattern(parts, flags=0):
            return re.compile(b"|".join(parts), flags) if parts else None

        self._anywhere = [(VALUE, pattern(split(secrets))), (FORMAT, scrub.TOKEN_FORMATS), (FORMAT, _FORMATS),
                          (HOME, pattern(split(identity.homes, rb"(?!" + _ALNUM + rb")")))]
        self._plain = [(USER, pattern(words(identity.users), re.I)), (HOST, pattern(words(identity.hosts), re.I))]

    def find(self, data: bytes) -> tuple[str, ...]:
        """The kinds of hit in ``data``, none when it can be published."""
        texts = _texts(data)
        found = {kind for kind, pattern in self._anywhere + self._plain if pattern and any(map(pattern.search, texts))}
        for text in texts:
            for part in _decoded(text):
                found |= {kind for kind, pattern in self._anywhere if pattern and pattern.search(part)}
        return tuple(kind for kind in (VALUE, FORMAT, HOME, USER, HOST) if kind in found)


def of(environ) -> Scanner:
    """The scanner of a run's environment: its credentials, and whose account and machine this is. Raises
    ``scrub.ScrubError`` for a credential that is too short to look for."""
    return Scanner(scrub.secrets(environ), identity(environ))
