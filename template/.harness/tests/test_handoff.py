import stat
from pathlib import Path

from support import RepoCase

from core.records import handoff

#: The continuation skill's section order, cut short: Agent Outputs, then the Post-mortem last.
SKELETON = ("# T-1\n\n## Current state\n- RED on AC-02\n\n## Next steps\n- GREEN AC-02\n\n"
            "## Agent Outputs\n\n## Post-mortem\n### Memory queue\n- m\n")


class Where(RepoCase):
    def test_a_relative_name_is_under_the_checkout_or_the_given_root(self):
        st = {"handoff": "work/handoffs/core/T-1.md"}
        self.assertEqual(handoff.path(self.cfg, st), self.root / "work/handoffs/core/T-1.md")
        self.assertEqual(handoff.path(self.cfg, st, root=Path("/slots/a")), Path("/slots/a/work/handoffs/core/T-1.md"))

    def test_an_absolute_name_stays_and_no_name_is_none(self):
        self.assertEqual(handoff.path(self.cfg, {"handoff": "/x/T-1.md"}, root=Path("/slots/a")), Path("/x/T-1.md"))
        self.assertIsNone(handoff.path(self.cfg, {}))
        self.assertIsNone(handoff.path(self.cfg, None))

    def test_a_bare_name_resolves_the_same_way(self):
        self.assertEqual(handoff.resolve(self.cfg, "work/h.md"), self.root / "work/h.md")
        self.assertIsNone(handoff.resolve(self.cfg, ""))

    def test_the_mutants_live_beside_it(self):
        self.assertEqual(handoff.mutants_dir(Path("/w/h/T-1.md")), Path("/w/h/mutants"))


class Add(RepoCase):
    def setUp(self):
        super().setUp()
        self.file = self.write("work/handoffs/core/T-1.md", SKELETON)

    def test_an_entry_goes_at_the_end_of_its_section(self):
        handoff.add(self.file, "## Agent Outputs", "\n### one")
        handoff.add(self.file, "## Agent Outputs", "\n### two")
        body = self.file.read_text()
        self.assertIn("## Agent Outputs\n\n### one\n\n### two\n\n## Post-mortem\n", body)

    def test_a_missing_section_opens_before_the_post_mortem_which_stays_last(self):
        handoff.add(self.file, "## allowed_paths amendments", "- `a`")
        handoff.add(self.file, "## allowed_paths amendments", "- `b`")
        body = self.file.read_text()
        self.assertIn("\n\n## allowed_paths amendments\n- `a`\n- `b`\n\n## Post-mortem\n", body)
        self.assertTrue(body.endswith("### Memory queue\n- m\n"))

    def test_without_a_post_mortem_the_section_opens_at_the_end(self):
        self.file.write_text("# T-1\n\n## Current state\n- x\n")
        handoff.add(self.file, "## Agent Outputs", "\n### one")
        self.assertEqual(self.file.read_text(), "# T-1\n\n## Current state\n- x\n\n## Agent Outputs\n\n### one\n")

    def test_the_write_leaves_no_temporary_file(self):
        handoff.add(self.file, "## Agent Outputs", "\n### one")
        self.assertEqual([p.name for p in self.file.parent.iterdir()], ["T-1.md"])

    def test_a_failed_write_leaves_the_handoff_as_it_was(self):
        with self.assertRaises(UnicodeEncodeError):  # a lone surrogate cannot be written as UTF-8
            handoff.add(self.file, "## Agent Outputs", "\n### \ud800")
        self.assertEqual(self.file.read_text(), SKELETON)
        self.assertEqual([p.name for p in self.file.parent.iterdir()], ["T-1.md"])

    def test_the_file_keeps_its_mode(self):
        for mode in (0o644, 0o664):
            with self.subTest(oct(mode)):
                self.file.chmod(mode)
                handoff.add(self.file, "## Agent Outputs", "\n### one")
                self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), mode)


class Sections(RepoCase):
    def test_named_sections_in_the_order_asked_heading_included(self):
        file = self.write("work/h.md", SKELETON)
        self.assertEqual(handoff.sections(file, ("Next steps", "Current state", "Absent")),
                         ["## Next steps", "- GREEN AC-02", "", "## Current state", "- RED on AC-02", ""])

    def test_a_missing_file_or_no_handoff_gives_nothing(self):
        self.assertEqual(handoff.sections(self.root / "nope.md", ("Next steps",)), [])
        self.assertEqual(handoff.sections(None, ("Next steps",)), [])
