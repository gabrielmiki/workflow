"""WF-110 AC-04: a known token format stops the commit.  @ac(WF-110:AC-04)"""

import base64
import json
import unittest

from bench_commit_support import a_run, committed, edited, stopped

KIND = "a token format"
# Put together here, so this file holds no string in a token's format.
ANT = "sk-" + "ant-" + "Ab3_-" * 4
FORMATS = {
    "Anthropic": ANT,
    "OpenAI, project": "sk-" + "proj-" + "Ab3_-" * 4,
    "OpenAI, service account": "sk-" + "svcacct-" + "Ab3_-" * 4,
    "OpenAI, admin": "sk-" + "admin-" + "Ab3_-" * 4,
    "OpenAI, old": "sk-" + "Ab3C" * 10,
    **{f"GitHub, {p}": f"gh{p}_" + "Ab3C" * 9 for p in "pousr"},
    "GitHub, fine-grained": "github" + "_pat_" + "Ab3_" * 5 + "xy",
    "AWS": "AK" + "IA" + "AB3C" * 4,
    "AWS, session": "AS" + "IA" + "AB3C" * 4,
    "a private key": "-----BEGIN " + "RSA PRIVATE KEY-----",
    "a private key, no kind": "-----BEGIN " + "PRIVATE KEY-----",
}


def split(token, at=12):
    return f"the key\n{token[:at]}\n  {token[at:]} was"


class Stops(unittest.TestCase):
    def test_every_format(self):
        """@ac(WF-110:AC-04)"""
        w, folder = a_run(self)
        rows, parts = {name: f"it said {token}, and" for name, token in FORMATS.items()}, dict(FORMATS)
        for name in ("Anthropic", "OpenAI, project", "OpenAI, old", "AWS", "GitHub, p"):
            rows[f"{name}, over lines after a word"] = split(FORMATS[name])
            rows[f"{name}, over lines in a JSON string"] = json.dumps(split(FORMATS[name]))
            parts[f"{name}, over lines after a word"] = parts[f"{name}, over lines in a JSON string"] = FORMATS[name][12:]
        rows["a private key, over lines after a word"] = "key-----BEGIN " + "RSA\n  PRIVATE\nKEY-----"
        rows["Anthropic, in base64"] = base64.b64encode(f"x{ANT}".encode()).decode()
        rows["Anthropic, right after a word"] = "key" + ANT
        parts["Anthropic, right after a word"] = ANT
        for name, text in rows.items():
            with self.subTest(name), edited(folder / "b" / "records.jsonl", text.encode()):
                stopped(self, w, folder, "b/records.jsonl", KIND, parts.get(name, text))
        with self.subTest("UTF-16"), edited(folder / "b" / "records.jsonl", ANT.encode("utf-16")):
            stopped(self, w, folder, "b/records.jsonl", KIND)

    def test_one_character_less(self):
        """@ac(WF-110:AC-04)  Each length is the limit, and what only looks like a token is committed."""
        w, folder = a_run(self)
        short = [t[:-1] for n, t in FORMATS.items() if "private" not in n]
        text = " ".join(json.dumps(s) for s in [*short, "sk-" + "ant-abc", "0123456789abcdef" * 4, "a" * 40,
                                                "task-" + "Ab3C" * 10, "XAK" + "IA" + "AB3C" * 4])
        with edited(folder / "b" / "records.jsonl", text.encode()):
            committed(self, w, folder)

    def test_the_scrubs_format_is_the_scans(self):
        """@ac(WF-110:AC-04)  ``scrub`` owns the Anthropic format; the scan's split form must not drift from it."""
        from bench import scrub
        try:
            from bench import scan
        except ImportError as e:
            self.fail(f"bench.scan is not importable: {e}")
        found = scan.Scanner([], scan.Identity((), (), ())).find
        for n in range(17, 24):
            token = "sk-" + "ant-" + "x" * n
            with self.subTest(n):
                want = (KIND,) if scrub.TOKEN_FORMATS.search(token.encode()) else ()
                self.assertEqual(found(token.encode()), want)
                self.assertEqual(found("\n".join(token).encode()), want)


if __name__ == "__main__":
    unittest.main()
