"""WF-124 AC-03: only the whole home is replaced."""

import unittest

from guard_home_support import UNSET, HomeCase, passwd_home

ROWS = [
    ("/home/al", "/home/alice/x.py", "/home/alice/x.py"),
    ("/home/al/", "/home/al/x.py", "~/x.py"),
    ("/home/al", "/HOME/AL/x.py", "/HOME/AL/x.py"),
    ("/home/al", "/srv/home/al/x.py", "/srv~/x.py"),
    ("/home/al", "/tmp/c/-home-alice-GitHub/f.py", "/tmp/c/-home-alice-GitHub/f.py"),
    ("/home/al", "/tmp/c/-home-al/f.py", "/tmp/c/-~/f.py"),
    ("/h", "/tmp/x-h-y/f.py", "/tmp/x-h-y/f.py"),
    ("/", "/etc/hosts", "/etc/hosts"),
    ("/", "/tmp/claude-1000/-x-y/f.py", "/tmp/claude-1000/-x-y/f.py"),
    ("al", "/home/hal/x.py", "/home/hal/x.py"),
    ("al", "/tmp/c/al-x/f.py", "/tmp/c/al-x/f.py"),
]


class WholeHomeOnly(HomeCase):
    def test_only_the_whole_home_is_replaced(self):
        """@ac(WF-124:AC-03)"""
        for home, path, expected in ROWS:
            with self.subTest(home=home, path=path):
                self.assert_recorded(path, expected, home=home)

    def test_unset_or_empty_home_falls_back_to_the_system_home(self):
        """@ac(WF-124:AC-03)"""
        system = passwd_home()
        if system is None:
            self.skipTest("the account's passwd home is '/' or missing")
        for home in (UNSET, ""):
            with self.subTest(home="unset" if home is UNSET else "empty"):
                self.assert_recorded(f"{system.rstrip('/')}/x.py", "~/x.py", home=home)

    def test_a_root_home_does_not_fall_back(self):
        """@ac(WF-124:AC-03)"""
        system = passwd_home()
        if system is None:
            self.skipTest("the account's passwd home is '/' or missing")
        path = f"{system.rstrip('/')}/x.py"
        self.assert_recorded(path, path, home="/")


if __name__ == "__main__":
    unittest.main()
