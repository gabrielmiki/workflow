"""WF-110 AC-03: a token value stops the commit.  @ac(WF-110:AC-03)"""

import base64
import json
import subprocess
import unittest
from unittest import mock

from bench_ab_support import GIT, TOKENS
from bench_commit_support import (ALWAYS, FLOOR_RECORDS, a_run, commit, commit_world, committed, edited, finished,
                                  nothing_committed, stopped, tool_records)

TOKEN = TOKENS["CLAUDE_CODE_OAUTH_TOKEN"]
KIND = "a token value"


def b64(text, lead="", url=False):
    made = base64.b64encode((lead + text).encode())
    return (made.translate(bytes.maketrans(b"+/", b"-_")) if url else made).decode()


FORMS = {
    "raw": TOKEN,
    "in a JSON string": json.dumps({"error": f"it said {TOKEN}."}),
    "base64": b64(TOKEN),
    "base64, second alignment": b64(TOKEN, "x"),
    "base64, third alignment": b64(TOKEN, "xy"),
    "base64, no padding": f"({b64(TOKEN, 'xy').rstrip('=')})",
    "base64, the URL alphabet": b64(TOKEN, "\u00ff\u00ff\u00fe\u00be", url=True),
    "base64, over lines": "\n".join(b64(TOKEN)[i:i + 10] for i in range(0, 40, 10)),
    "base64, over lines, in a JSON string": json.dumps("\n".join(b64(TOKEN)[i:i + 10] for i in range(0, 40, 10))),
    "over lines": f"it said {TOKEN[:9]}\n   {TOKEN[9:]} then",
    "over lines, in a JSON string": json.dumps(f"it said {TOKEN[:9]}\r\n\t{TOKEN[9:]} then"),
    "its letters escaped": "".join(f"\\u{ord(c):04x}" for c in TOKEN),
    "its letters escaped, in a JSON string": json.dumps("".join(f"\\u{ord(c):04x}" for c in TOKEN)),
}


def scan_of(case):
    try:
        from bench import scan
    except ImportError as e:
        case.fail(f"bench.scan is not importable: {e}")
    return scan.of


class Stops(unittest.TestCase):
    def test_every_form(self):
        """@ac(WF-110:AC-03)"""
        w, folder = a_run(self)
        for form, text in FORMS.items():
            with self.subTest(form), edited(folder / "report.md", text.encode()):
                stopped(self, w, folder, "report.md", KIND, TOKEN)
        for order in ("utf-16-le", "utf-16-be"):
            with self.subTest(order), edited(folder / "report.md", TOKEN.encode(order)):
                stopped(self, w, folder, "report.md", KIND, TOKEN)
        with self.subTest("UTF-16 in base64"), edited(folder / "report.md", base64.b64encode(TOKEN.encode("utf-16"))):
            stopped(self, w, folder, "report.md", KIND, TOKEN)
        committed(self, w, folder)

    def test_every_file(self):
        """@ac(WF-110:AC-03)"""
        w = commit_world(self)
        w.plant = False
        w, folder = a_run(self, w)
        (folder / "validation.json").write_text("{}\n")
        for name in [*ALWAYS, *FLOOR_RECORDS, "validation.json"]:
            with self.subTest(name), edited(folder / name, TOKEN.encode()):
                stopped(self, w, folder, name, KIND, TOKEN)
        manifest = json.loads((folder / "manifest.json").read_text())
        manifest["model"] = TOKEN
        with self.subTest("a manifest that is one"), edited(folder / "manifest.json", b""):
            (folder / "manifest.json").write_text(json.dumps(manifest))
            stopped(self, w, folder, "manifest.json", KIND, TOKEN)

    def test_every_variable(self):
        """@ac(WF-110:AC-03)  Also one whose value JSON escapes."""
        w, folder = a_run(self)
        for name in TOKENS:
            value = f'{TOKENS[name]}"\\end'
            env = {**w.environ, name: value}
            for text in (value, json.dumps(value)):
                with self.subTest(name), edited(folder / "a" / "records.jsonl", text.encode()):
                    with nothing_committed(self, w, folder):
                        code, _, err = commit(self, w, folder, environ=env)
                    self.assertEqual(code, 2, err)
                    self.assertIn("a/records.jsonl", err)
                    self.assertNotIn(TOKENS[name], err)

    def test_every_file_with_a_hit_is_named(self):
        """@ac(WF-110:AC-03)"""
        w, folder = a_run(self)
        with edited(folder / "report.md", TOKEN.encode()), edited(folder / "b" / "records.jsonl", TOKEN.encode()):
            stopped(self, w, folder, "report.md", KIND)
            stopped(self, w, folder, "b/records.jsonl", KIND)

    def test_without_the_runs_credential(self):
        """@ac(WF-110:AC-03)  The scan would not know what to look for."""
        w, folder = a_run(self)
        env = {k: v for k, v in w.environ.items() if k != "CLAUDE_CODE_OAUTH_TOKEN"}
        with nothing_committed(self, w, folder):
            code, _, err = commit(self, w, folder, environ=env)
        self.assertEqual(code, 2)
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN", err)


class ShortValues(unittest.TestCase):
    def test_the_shortest_value_in_base64(self):
        """@ac(WF-110:AC-03)  Eight characters, the least ``scrub`` takes, alone in quotes."""
        w, folder = a_run(self)
        w.environ["CLAUDE_CODE_OAUTH_TOKEN"] = "q7RzT2pX"
        for lead in ("", "x", "xy"):
            with self.subTest(lead), edited(folder / "report.md", f'"{b64("q7RzT2pX", lead)}"'.encode()):
                stopped(self, w, folder, "report.md", KIND, "q7RzT2pX")

    def test_a_value_too_short_to_look_for(self):
        """@ac(WF-110:AC-03)"""
        w, folder = a_run(self)
        with nothing_committed(self, w, folder):
            code, _, err = commit(self, w, folder, environ={**w.environ, "ANTHROPIC_API_KEY": "abc"})
        self.assertEqual(code, 2, err)
        self.assertIn("ANTHROPIC_API_KEY", err)
        self.assertNotIn("abc", err)


class Scrubbed(unittest.TestCase):
    def test_the_new_files_of_a_run_are_scrubbed_too(self):
        """@ac(WF-110:AC-03)  A ref named like the token: no file of the run folder has it, the manifest included."""
        w = commit_world(self)
        subprocess.run([*GIT, "-C", str(w.repo), "branch", TOKEN, "base"], check=True)
        code, _, err, folder = finished(self, w, local=True, base=TOKEN)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("[REDACTED]", (folder / "manifest.json").read_text())
        for path in folder.rglob("*"):
            if path.is_file():
                self.assertNotIn(TOKEN.encode(), path.read_bytes(), path)
        committed(self, w, folder)


class StopsARun(unittest.TestCase):
    def test_what_the_scrub_does_not_see(self):
        """@ac(WF-110:AC-03)  An agent's error message: no comment and no commit, and the report is there."""
        told = {"exception": f"it said {b64(TOKEN)}", "exception_type": "AgentTimeoutError", "reward": 0.0}
        w = commit_world(self, plan={"t1:model": told})
        with nothing_committed(self, w):
            code, out, err, folder = finished(self, w, "--pr", "5")
        self.assertEqual(code, 0, err)
        self.assertIn(b64(TOKEN), (folder / "a" / "records.jsonl").read_text())
        self.assertEqual(out.splitlines()[-1], f"report: {folder / 'report.md'}")
        self.assertIn("a/records.jsonl", err)
        self.assertIn("b/records.jsonl", err)
        self.assertNotIn(b64(TOKEN), err)

    def test_the_posted_report_is_the_scanned_one(self):
        """@ac(WF-110:AC-03)  The file changes after the scan, with and without ``--local``."""
        for local in (True, False):
            with self.subTest(local=local):
                w = commit_world(self)
                real = scan_of(self)
                seen = []

                def of(environ):
                    """The scanner; once it has read the report, the file holds something else."""
                    scanner = real(environ)
                    find = scanner.find

                    def found(data):
                        for path in w.results.glob("*/report.md"):
                            if path.read_bytes() == data:
                                seen.append(data)
                                path.write_text(f"it said {TOKEN}\n")
                        return find(data)
                    scanner.find = found
                    return scanner
                with mock.patch("bench.scan.of", of):
                    code, _, err, folder = finished(self, w, "--pr", "5", local=local)
                self.assertEqual((code, err), (0, ""))
                self.assertIn(TOKEN, (folder / "report.md").read_text())
                self.assertEqual([w.gh_body.read_bytes()], seen)

    def test_a_report_kept_local_is_scanned_before_the_comment(self):
        """@ac(WF-110:AC-03)  Only the report leaves then, so only it is scanned."""
        w = commit_world(self, plan={"t1:model": {"exception": f"it said {b64(TOKEN)}", "exception_type": "AgentTimeoutError",
                                                  "reward": 0.0}})
        code, _, err, _ = finished(self, w, "--pr", "5", local=True)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual([r["argv"][:2] for r in tool_records(w, "gh")], [["pr", "comment"]])
        name = b64(TOKEN).rstrip("=")
        subprocess.run([*GIT, "-C", str(w.repo), "branch", name, "base"], check=True)
        with nothing_committed(self, w):
            code, _, err, folder = finished(self, w, "--pr", "5", local=True, base=name)
        self.assertEqual(code, 0, err)
        self.assertIn(name, (folder / "report.md").read_text())
        self.assertIn("report.md", err)
        self.assertNotIn(name, err)


if __name__ == "__main__":
    unittest.main()
