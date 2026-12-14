"""WF-110 AC-05: a home path, the username or the host name stops the commit.  @ac(WF-110:AC-05)

The account is ``jdoe`` with the home ``/home/jdoe``, on ``thinkpad.lan`` (``bench_ab_support.machine``)."""

import base64
import json
import unittest

from bench_commit_support import a_run, commit, committed, edited, nothing_committed, stopped

HOME_PATH, USERNAME, HOST_NAME = "the home path", "the username", "the host name"
# HOME of the environment is another folder, so a row for the home path is not one for the username too.
OTHER = "/data/people/x1"


class Stops(unittest.TestCase):
    def rows(self, kind, rows, **env):
        w, folder = a_run(self)
        w.environ.update(env)
        for name, text in rows.items():
            data = text if isinstance(text, bytes) else text.encode()
            with self.subTest(name), edited(folder / "a" / "records.jsonl", data):
                stopped(self, w, folder, "a/records.jsonl", kind)
        committed(self, w, folder)

    def test_the_home_path(self):
        """@ac(WF-110:AC-05)"""
        self.rows(HOME_PATH, {
            "alone": OTHER,
            "a file in it": f"no such file: {OTHER}/work/x.py",
            "with escaped slashes": json.dumps(f"{OTHER}/x").replace("/", "\\/"),
            "UTF-16": OTHER.encode("utf-16"),
            "base64": base64.b64encode(f"{OTHER}/x".encode()),
            "base64, to its end": base64.b64encode(f"in {OTHER}".encode()),
            "over lines, a word after it": f"in {OTHER[:9]}\n{OTHER[9:]} is",
            "percent-encoded": "file%3A%2F%2F%2Fdata%2fpeople%2Fx1%2Fa",
        }, HOME=OTHER + "/")

    def test_a_short_home_path_in_base64(self):
        """@ac(WF-110:AC-05)  Alone in quotes: ``/root`` is 7 characters of base64."""
        for home in ("/root", "/home/al"):
            self.rows(HOME_PATH, {f"{home}{more}": f'"{base64.b64encode((home + more).encode()).decode()}"' for more in ("", "/", "/x")},
                      HOME=home)

    def test_the_home_of_the_account(self):
        """@ac(WF-110:AC-05)  Also when $HOME says another one, or nothing."""
        self.rows(HOME_PATH, {"alone": "/home/jdoe"}, HOME=OTHER)
        self.rows(HOME_PATH, {"alone": "/home/jdoe"}, HOME="")

    def test_the_username(self):
        """@ac(WF-110:AC-05)"""
        self.rows(USERNAME, {
            "alone": "by jdoe.", "a folder of another path": "/mnt/c/Users/jdoe/x", "another case": "C:\\Users\\JDoe",
            "joined by _": "x_jdoe_y", "joined by -": "x-jdoe-y", "UTF-16": " jdoe ".encode("utf-16-le"),
            "after an escaped line break": json.dumps("by\njdoe"), "its letters escaped": "\\u006adoe",
            "after a colour": json.dumps("by \x1b[1;32mjdoe\x1b[0m"), "after a colour, as it is": "by \x1b[32mjdoe",
            "in a percent-encoded path": "%2Fmnt%2Fjdoe%2Fx",
            "after a line break escaped four times": json.dumps(json.dumps(json.dumps(json.dumps("by\njdoe")))),
        }, USER="", LOGNAME="")

    def test_the_names_of_the_environment(self):
        """@ac(WF-110:AC-05)"""
        self.rows(USERNAME, {"USER": "by maria", "LOGNAME": "by joana"}, USER="maria", LOGNAME="joana")

    def test_the_host_name(self):
        """@ac(WF-110:AC-05)"""
        self.rows(HOST_NAME, {
            "alone": "on thinkpad:", "with its domain": "on thinkpad.lan", "another case": "ThinkPad",
            "UTF-16": " thinkpad ".encode("utf-16-be"), "after an escaped line break": json.dumps("on\nthinkpad"),
        })


    def test_a_hit_only_in_the_text_of_the_pr(self):
        """@ac(WF-110:AC-05)"""
        w, folder = a_run(self)
        word = "credentials"
        self.assertNotIn(word.encode(), b"".join(p.read_bytes() for p in folder.glob("*.*")) + (folder / "a" / "records.jsonl").read_bytes())
        with nothing_committed(self, w, folder):
            code, _, err = commit(self, w, folder, environ={**w.environ, "USER": word})
        self.assertEqual(code, 2, err)
        self.assertIn("the PR's text", err)
        self.assertIn(USERNAME, err)
        committed(self, w, folder)


class DoesNotStop(unittest.TestCase):
    def test_what_is_no_hit(self):
        """@ac(WF-110:AC-05)"""
        w, folder = a_run(self)
        w.environ["HOME"] = "/data/al"
        with edited(folder / "a" / "records.jsonl", b"/data/alice jdoes ajdoe jdoe2 thinkpads j doe jd\noe think pad /home/x"):
            committed(self, w, folder)

    def test_a_home_of_the_root_folder_and_localhost(self):
        """@ac(WF-110:AC-05)  As in a container: they are in any text."""
        from unittest import mock
        for host in ("localhost", "localhost.localdomain", ""):
            with self.subTest(host):
                w, folder = a_run(self)
                w.environ["HOME"] = "/"
                with mock.patch("bench_ab_support.HOME", "/"), mock.patch("bench_ab_support.HOST", host), \
                        edited(folder / "a" / "records.jsonl", b"see / on localhost, localdomain"):
                    committed(self, w, folder)

    def test_an_account_without_an_entry(self):
        """@ac(WF-110:AC-05)  A container's numeric user: the environment's names are still looked for."""
        from unittest import mock

        import bench_ab_support
        w, folder = a_run(self)
        w.environ["USER"] = "maria"
        real = bench_ab_support.machine

        def without():
            import contextlib

            @contextlib.contextmanager
            def manager():
                with real(), mock.patch("pwd.getpwuid", side_effect=KeyError("uid not found")):
                    yield
            return manager()
        with mock.patch("bench_ab_support.machine", without):
            with edited(folder / "a" / "records.jsonl", b"by maria"), nothing_committed(self, w, folder):
                code, _, err = commit(self, w, folder)
            self.assertEqual(code, 2)
            self.assertIn(USERNAME, err)
            committed(self, w, folder)


if __name__ == "__main__":
    unittest.main()
