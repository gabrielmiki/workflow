"""Shared by the WF-165 tests (tools/run_feedback.py): a scratch run record, image fixtures, a bytes-I/O runner.

Not a test module (``unittest discover`` collects only ``test*.py``). The script is run as a subprocess with bytes
on stdout and stderr, so the tests see what a user sees, byte for byte: the exit code, the two streams and the
record folder. The valid images look like real files: the PNG has two IDAT chunks and a tEXt chunk, the JPEG was
written by macOS ``sips`` (APP0, Exif, APP13, DQT, SOF0, DHT), the WebP is a 1x1 lossless file.
"""

import base64
import datetime
import importlib.util
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "run_feedback.py"
DOT = "·"

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# A 2x2 JPEG made by `sips -s format jpeg` from a 2x2 RGB PNG.
JPEG = bytes.fromhex(
    "ffd8ffe000104a46494600010100004800480000ffe1004c4578696600004d4d002a00000008000187690004000000010000"
    "001a000000000003a00100030000000100010000a00200040000000100000002a0030004000000010000000200000000ffed"
    "003850686f746f73686f7020332e30003842494d04040000000000003842494d0425000000000010d41d8cd98f00b204e980"
    "0998ecf8427effc00011080002000203012200021101031101ffc4001f000001050101010101010000000000000000010203"
    "0405060708090a0bffc400b5100002010303020403050504040000017d010203000411051221314106135161072271143281"
    "91a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738393a434445464748494a535455565758"
    "595a636465666768696a737475767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7"
    "b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9faffc4001f0100030101"
    "010101010101010000000000000102030405060708090a0bffc400b511000201020404030407050404000102770001020311"
    "04052131061241510761711322328108144291a1b1c109233352f0156272d10a162434e125f11718191a262728292a353637"
    "38393a434445464748494a535455565758595a636465666768696a737475767778797a82838485868788898a929394959697"
    "98999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae2e3e4e5e6e7e8e9eaf2f3"
    "f4f5f6f7f8f9faffdb0043001b1b1b1b1b1b2f1b1b2f422f2f2f425942424242597059595959597088707070707070888888"
    "8888888888a3a3a3a3a3a3bebebebebed5d5d5d5d5d5d5d5d5d5ffdb0043012123233632365d32325ddf977c97dfdfdfdfdf"
    "dfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfdfffdd000400"
    "01ffda000c03010002110311003f0093cb8ffba3f2a3cb8ffba3f2a7515c051fffd9")

# A 1x1 lossless WebP (RIFF, WEBP, one VP8L chunk).
WEBP = base64.b64decode("UklGRhoAAABXRUJQVlA4TA0AAAAvAAAAEAcQERGIiP4HAA==")

# A 1x1 GIF89a: a real image in a format the script does not take.
GIF = (b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00"
       b",\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")

HEADER = re.compile(rb"^## (FB-\d{2,}) \xc2\xb7 (\S+) \xc2\xb7 (\d{4}-\d{2}-\d{2})$")


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(seed: int = 0) -> bytes:
    """A 2x2 RGB PNG: IHDR, tEXt, the image data split over two IDAT chunks, IEND. ``seed`` changes the pixels."""
    rows = b"".join(b"\x00" + bytes([seed % 256, 0x80, 0x40]) * 2 for _ in range(2))
    data = zlib.compress(rows)
    half = len(data) // 2
    return (PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
            + chunk(b"tEXt", b"Comment\x00made-up fixture")
            + chunk(b"IDAT", data[:half]) + chunk(b"IDAT", data[half:]) + chunk(b"IEND", b""))


def png_bad_crc() -> bytes:
    """A valid PNG with one byte of its tEXt chunk's data flipped; length, type and CRC fields are untouched."""
    data = bytearray(png())
    at = data.index(b"tEXt") + 4 + 2
    data[at] ^= 0x01
    return bytes(data)


def png_truncated() -> bytes:
    whole = png()
    return whole[: len(whole) // 2]


def jpeg_without_eoi() -> bytes:
    return JPEG[:-2]


def webp_wrong_size() -> bytes:
    data = bytearray(WEBP)
    struct.pack_into("<I", data, 4, struct.unpack_from("<I", data, 4)[0] + 2)
    return bytes(data)


def fence_for(text: bytes) -> bytes:
    longest = max((len(run) for run in re.findall(rb"`+", text)), default=0)
    return b"`" * max(3, longest + 1)


def item(item_id: str, tag: str, date: str, images: list, text: bytes) -> bytes:
    """The bytes of one item as the ticket's item format writes it."""
    fence = fence_for(text)
    head = f"## {item_id} {DOT} {tag} {DOT} {date}\n".encode()
    cites = b"".join(f"![{Path(n).stem}](images/{n})\n".encode() for n in images)
    return head + cites + b"\n" + fence + b"\n" + text + b"\n" + fence + b"\n"


def items(data: bytes) -> list:
    """Every item in a feedback file, in file order, as ``(id, tag, image lines, text)``. A header line inside a
    fence is text, not an item."""
    lines = data.split(b"\n")
    found, i = [], 0
    while i < len(lines):
        m = HEADER.match(lines[i])
        i += 1
        if not m:
            continue
        cites = []
        while lines[i].startswith(b"!["):
            cites.append(lines[i])
            i += 1
        assert lines[i] == b"", f"no blank line after the header of {m.group(1)}"
        fence = lines[i + 1]
        assert len(fence) >= 3 and set(fence) == {ord("`")}, f"no fence in {m.group(1)}"
        i += 2
        body = []
        while lines[i] != fence:
            body.append(lines[i])
            i += 1
        i += 1
        found.append((m.group(1).decode(), m.group(2).decode(), cites, b"\n".join(body)))
    return found


def load_script():
    """The script as a module, for the faults a subprocess cannot inject (a failing fsync)."""
    spec = importlib.util.spec_from_file_location("run_feedback", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def utc_today() -> str:
    return datetime.datetime.now(datetime.timezone.utc).date().isoformat()


class Case(unittest.TestCase):
    """A scratch folder with a runs dir holding a record ``r1`` (a folder with ``meta.json``), and a folder of
    source images outside the runs dir."""

    #: seconds one run of the script may take; the script waits for the run's lock without a timeout, so a lock
    #: left held would otherwise hang the suite
    TIMEOUT = 120

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wf165-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.runs = self.tmp / "runs"
        self.src = self.tmp / "src"
        self.src.mkdir()
        self.record = self.make_record("r1")

    def make_record(self, name: str) -> Path:
        folder = self.runs / name
        folder.mkdir(parents=True)
        (folder / "meta.json").write_text(json.dumps({"skill": "made-up"}))
        return folder

    def source(self, name: str, data: bytes) -> Path:
        path = self.src / name
        path.write_bytes(data)
        return path

    def run_argv(self, argv: list) -> subprocess.CompletedProcess:
        """Run the script with exactly these arguments; stdout and stderr are bytes."""
        return subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True, timeout=self.TIMEOUT)

    def argv(self, text: str, tag: str = "note", run: str = "r1", images=(), json_out: bool = True) -> list:
        opts = ["--tag", tag, "--run", run, "--runs-dir", str(self.runs)]
        if json_out:
            opts.append("--json")
        for img in images:
            opts += ["--img", str(img)]
        return [*opts, "--", text]

    def save(self, text: str, **kw) -> subprocess.CompletedProcess:
        return self.run_argv(self.argv(text, **kw))

    def save_ok(self, text: str, **kw) -> dict:
        """Run it, require exit 0, empty stderr and one JSON object on stdout; return the receipt."""
        done = self.save(text, **kw)
        self.assertEqual(done.returncode, 0, done.stderr.decode(errors="replace"))
        self.assertEqual(done.stderr, b"")
        return json.loads(done.stdout)

    def feedback(self, folder: Path | None = None) -> bytes:
        return ((folder or self.record) / "feedback.md").read_bytes()
