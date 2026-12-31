"""WF-179 AC-05: uncommitted changes to what an install copies mark the stamp dirty; others do not."""

import unittest

from install_stamp_support import HOOK, StampCase


class DirtySource(StampCase):
    def dirty_after(self, change) -> bool:
        src = self.make_source()
        (src / "notes.md").write_text("notes\n")
        self.commit(src, "notes")
        self.assertEqual(self.git(src, "status", "--porcelain").stdout, "")
        change(src)
        target = self.make_target()
        code, out = self.run_install(src, target)
        self.assertEqual(code, 0, out)
        return self.read_stamp(target, out).get("dirty")

    def test_tracked_edit_under_template_is_dirty(self):
        """@ac(WF-179:AC-05)"""
        def edit(src):
            (src / HOOK).write_text((src / HOOK).read_text() + "# local edit\n")
        self.assertIs(self.dirty_after(edit), True)

    def test_untracked_file_under_template_is_dirty(self):
        """@ac(WF-179:AC-05)"""
        self.assertIs(self.dirty_after(lambda src: (src / "template/new-file.md").write_text("x\n")), True)

    def test_bytecode_alone_is_clean(self):
        """@ac(WF-179:AC-05)"""
        def pyc(src):
            cache = src / "template/.harness/bin/__pycache__"
            cache.mkdir(parents=True, exist_ok=True)
            (cache / "x.pyc").write_bytes(b"\0")
        self.assertIs(self.dirty_after(pyc), False)

    def test_edit_outside_what_is_copied_is_clean(self):
        """@ac(WF-179:AC-05)"""
        self.assertIs(self.dirty_after(lambda src: (src / "notes.md").write_text("changed\n")), False)


if __name__ == "__main__":
    unittest.main()
