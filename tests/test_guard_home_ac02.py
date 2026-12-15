"""WF-124 AC-02: Claude Code's dashed form of the home is replaced too."""

import unittest
from pathlib import Path

from guard_home_support import USER, HomeCase, dashed


class DashedHome(HomeCase):
    def test_the_dashed_home_is_replaced(self):
        """@ac(WF-124:AC-02)"""
        d = dashed(self.h)
        rows = [
            (self.h, f"/tmp/claude-1000/{d}-GitHub-x/s1/scratchpad/f.py",
             "/tmp/claude-1000/-~-GitHub-x/s1/scratchpad/f.py", USER),
            (self.h, f"/tmp/claude-1000/-tmp-claude-1000-{d}-GitHub-x/f.py",
             "/tmp/claude-1000/-tmp-claude-1000--~-GitHub-x/f.py", USER),
        ]
        rows.append((self.h, f"/tmp/c/{d}", "/tmp/c/-~", USER))  # the dashed home ends the text
        rows.append((self.h, f"{d}/../../../x.py", "-~/../../../x.py", USER))  # and starts it (relative, climbs out)
        john = str(Path(self.t) / "home" / "john.doe")
        rows.append((john, f"/tmp/c/{dashed(john)}-GitHub-x/f.py", "/tmp/c/-~-GitHub-x/f.py", "john"))
        for home, path, expected, name in rows:
            with self.subTest(path=path):
                raw, _ = self.assert_recorded(path, expected, home=home)
                self.assertNotIn(name, raw)


if __name__ == "__main__":
    unittest.main()
