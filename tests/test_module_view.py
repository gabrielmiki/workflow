"""tools/module_view.py: the harness keeps to its layers (ADR-0005) and its tree (ADR-0006), and the generated views are current.

Run from the repository root: ``python3 -m unittest discover -s tests``.
"""

import contextlib
import io
import sys
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import module_view  # noqa: E402
from module_view import Module  # noqa: E402

LAYERS = [("L0", "0 Low", ["low"]), ("L1", "1 Mid", ["mid", "peer"]), ("L2", "2 High", ["high"])]
# Groups in the middle layer; "Rules" is the pure group of the real tool.
GROUPS = [("L1", "Rules", ["mid"]), ("L1", "Other", ["peer"])]


def mods(**imports):
    """Modules low, mid, peer and high; each keyword adds module-level imports, ``lazy_<name>``
    adds imports inside a function."""
    out = {m: Module(m, "") for m in ("low", "mid", "peer", "high")}
    for k, ts in imports.items():
        lazy = k.startswith("lazy_")
        mod = out[k.removeprefix("lazy_")]
        (mod.lazy if lazy else mod.top).update(ts)
    return out


class RealHarnessCase(unittest.TestCase):
    def test_the_harness_keeps_to_its_layers(self):
        self.assertEqual(module_view.check(module_view.modules()), [])

    def test_architecture_doc_is_current(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = module_view.main(["--check"])
        self.assertEqual(rc, 0, err.getvalue() + "Run: python3 tools/module_view.py")

    def test_each_layer_diagram_shows_hubs_as_notes(self):
        text = module_view.render(module_view.modules())
        core = text.split("### Core", 1)[1].split("### Commands", 1)[0]
        for hub in module_view.HUBS:
            self.assertIn(f'{hub}[["{hub} · used by', core)
            self.assertNotIn(f"--> {hub}\n", core)

    def test_every_exception_names_a_move_or_none(self):
        for a, b, move in module_view.EXCEPTIONS:
            self.assertIn(move, (None, *range(1, 6)), f"{a} → {b}")


class PackagedTreeCase(unittest.TestCase):
    """ADR-0006: a module's layer and group are its folders; ``ROOT`` holds the rest."""

    ROOT = [("L2", None, ["h"])]

    def tree(self, files: dict[str, str]) -> Path:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        files = {"h": "from commands.dispatch import verbs\n", **files}
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text)
        for rel in list(files):
            d = Path(rel).parent
            while d != Path("."):
                (root / d / "__init__.py").touch()
                d = d.parent
        return root

    def check(self, root: Path) -> list[str]:
        with mock.patch.object(module_view, "ROOT", self.ROOT):
            mods = module_view.modules(root)
            return module_view.layout_errors(root) + module_view.check(mods, outside_exceptions=[])

    def test_layer_and_group_come_from_the_folders(self):
        root = self.tree({"commands/dispatch/verbs.py": "", "core/records/state.py": "",
                          "commands/gates/gate.py": "from core.records import state\n"})
        with mock.patch.object(module_view, "ROOT", self.ROOT):
            layers, groups, errs = module_view.places(module_view.modules(root))
        self.assertEqual(errs, [])
        self.assertEqual([ms for _, _, ms in layers], [["state"], ["gate", "verbs"], ["h"]])
        self.assertEqual({t: ms for _, t, ms in groups if ms},
                         {"Records": ["state"], "Dispatch": ["verbs"], "Gates": ["gate"]})

    def test_every_absolute_import_form_resolves(self):
        root = self.tree({"commands/dispatch/verbs.py": 'COMMANDS = {"gate": "commands.gates.gate"}\n',
                          "commands/gates/gate.py": "from core.records import state\n"
                                                    "import core.tools.proc\n"
                                                    "from core.tools.clock import now\n",
                          "core/records/state.py": "", "core/tools/proc.py": "",
                          "core/tools/clock.py": ""})
        mods = module_view.modules(root)
        self.assertEqual(mods["gate"].top, {"state", "proc", "clock"})
        self.assertEqual(mods["verbs"].lazy, {"gate"})
        self.assertEqual(mods["h"].top, {"verbs"})
        self.assertEqual(self.check(root), [])

    def test_a_packaged_import_that_breaks_a_group_rule_fails(self):
        root = self.tree({"commands/dispatch/verbs.py": "", "core/records/state.py": "",
                          "core/tools/proc.py": "from core.records import state\n"})
        self.assertEqual(self.check(root),
                         ["proc (Tools) imports state (Records): Tools imports only Tools"])

    def test_a_relative_import_fails(self):
        root = self.tree({"commands/dispatch/verbs.py": "", "core/records/state.py": "",
                          "core/records/signals.py": "from . import state\n"})
        self.assertEqual(self.check(root),
                         ["signals has a relative import: imports are absolute (ADR-0006)"])

    def test_a_module_outside_a_group_folder_fails(self):
        root = self.tree({"commands/dispatch/verbs.py": "", "core/loose.py": "",
                          "core/misc/odd.py": "", "stray.py": ""})
        self.assertEqual(self.check(root), [
            "loose sits in core/, which is no layer and group folder",
            "odd sits in core/misc/, which is no layer and group folder",
            "stray sits at the root of bin/ but is not in ROOT: move it into its group's folder"])

    def test_root_entries_must_exist_and_sit_at_the_root(self):
        self.ROOT = [("L2", None, ["h"]), ("L0", "Records", ["state", "gone"])]
        root = self.tree({"commands/dispatch/verbs.py": "", "core/records/state.py": ""})
        self.assertEqual(self.check(root), ["ROOT lists state, which sits in core/records/: delete it",
                                            "ROOT lists gone, which does not exist"])

    def test_a_flat_module_in_root_keeps_its_place(self):
        self.ROOT = [("L2", None, ["h"]), ("L0", "Records", ["state"])]
        root = self.tree({"commands/dispatch/verbs.py": "", "state.py": "",
                          "core/tools/proc.py": "", "core/records/signals.py": "import state\n"})
        self.assertEqual(self.check(root), [])
        self.assertEqual(module_view.modules(root)["signals"].top, {"state"})

    def test_packages_are_present_and_empty(self):
        root = self.tree({"commands/dispatch/verbs.py": "", "core/records/state.py": "",
                          "core/tools/proc.py": ""})
        (root / "core/records/__init__.py").write_text("from core.records.state import *\n")
        (root / "core/tools/__init__.py").unlink()
        self.assertEqual(module_view.layout_errors(root), [
            "core/records/__init__.py is not empty: a package holds no code (ADR-0006)",
            "core/tools/__init__.py is missing: each package has one, empty"])

    def test_two_modules_with_one_name_fail(self):
        root = self.tree({"commands/dispatch/verbs.py": "", "core/records/state.py": "",
                          "commands/run/state.py": ""})
        self.assertEqual(module_view.layout_errors(root),
                         ["two modules are named state: commands/run/state.py and core/records/state.py"])

    def test_the_real_tree_has_a_valid_layout(self):
        self.assertEqual(module_view.layout_errors(), [])


class CheckCase(unittest.TestCase):
    def check(self, m, exceptions=(), groups=()):
        return module_view.check(m, LAYERS, list(exceptions), list(groups), outside_exceptions=[])

    def test_imports_to_the_layer_below_and_acyclic_same_layer_imports_pass(self):
        self.assertEqual(self.check(mods(high=["mid", "peer"], mid=["low", "peer"], peer=["low"])), [])

    def test_an_import_that_skips_a_layer_fails(self):
        errs = self.check(mods(lazy_high=["low"]))
        self.assertEqual(errs, ["high (2 High) imports low (0 Low), skipping 1 Mid"])

    def test_a_listed_skip_passes(self):
        self.assertEqual(self.check(mods(high=["low"]), [("high", "low", 2)]), [])

    def test_a_planted_upward_import_fails(self):
        errs = self.check(mods(lazy_low=["high"]))
        self.assertEqual(errs, ["low (0 Low) imports high (2 High), a higher layer"])

    def test_a_listed_upward_import_passes(self):
        self.assertEqual(self.check(mods(low=["high"]), [("low", "high", 1)]), [])

    def test_a_cycle_inside_a_layer_fails(self):
        errs = self.check(mods(mid=["peer"], lazy_peer=["mid"]))
        self.assertEqual(errs, ["import cycle in layer 1 Mid: mid ↔ peer"])

    def test_a_listed_import_breaks_the_cycle(self):
        self.assertEqual(self.check(mods(mid=["peer"], lazy_peer=["mid"]), [("peer", "mid", 7)]), [])

    def test_an_exception_for_a_removed_import_fails(self):
        errs = self.check(mods(), [("low", "high", 1)])
        self.assertEqual(errs, ["EXCEPTIONS lists low → high, but low no longer imports high: delete it"])

    def test_an_exception_for_an_import_that_keeps_the_rule_fails(self):
        down = self.check(mods(high=["mid"]), [("high", "mid", None)])
        no_cycle = self.check(mods(mid=["peer"]), [("mid", "peer", 7)])
        for errs, (a, b) in ((down, ("high", "mid")), (no_cycle, ("mid", "peer"))):
            self.assertEqual(errs, [f"EXCEPTIONS lists {a} → {b}, which no longer breaks the rule: "
                                    "delete it"])

    def test_a_module_without_a_layer_fails(self):
        m = mods()
        m["new"] = Module("new", "")
        self.assertEqual(self.check(m), ["module new has no layer in LAYERS"])

    def test_a_listed_module_that_does_not_exist_fails(self):
        m = mods()
        del m["peer"]
        self.assertEqual(self.check(m), ["LAYERS lists peer, which does not exist"])


class GroupCase(unittest.TestCase):
    def check(self, m, groups=GROUPS):
        return module_view.check(m, LAYERS, [], list(groups), outside_exceptions=[])

    def test_a_rule_importing_another_group_fails(self):
        errs = self.check(mods(mid=["peer", "low"]))
        self.assertEqual(errs, [
            "mid (Rules) imports low: a rule imports only other rules, clock, globs",
            "mid (Rules) imports peer: a rule imports only other rules, clock, globs"])

    def test_a_rule_importing_an_allowed_tool_passes(self):
        with mock.patch.object(module_view, "PURE_ALLOWED", {"low"}):
            self.assertEqual(self.check(mods(mid=["low"])), [])

    def test_a_module_without_a_group_in_a_grouped_layer_fails(self):
        self.assertEqual(self.check(mods(), [("L1", "Rules", ["mid"])]),
                         ["module peer has no group in 1 Mid"])

    def test_a_group_listing_a_module_of_another_layer_fails(self):
        errs = self.check(mods(), GROUPS + [("L2", "Top", ["low"])])
        self.assertEqual(errs, ["group Top lists low, which is not in 2 High",
                                "module high has no group in 2 High"])

    def test_a_module_in_two_groups_fails(self):
        errs = self.check(mods(), GROUPS + [("L1", "Again", ["mid"])])
        self.assertEqual(errs, ["mid is in two groups: Rules and Again"])


class GroupImportsCase(unittest.TestCase):
    # Middle layer: "Top" may import only "Base"; "Base" has no rule of its own.
    GROUPS = [("L1", "Top", ["mid"]), ("L1", "Base", ["peer"])]

    def check(self, m, rules):
        return module_view.check(m, LAYERS, [], self.GROUPS, rules, outside_exceptions=[])

    def test_a_group_importing_a_group_its_rule_allows_passes(self):
        self.assertEqual(self.check(mods(mid=["peer"]), {"Top": {"Base"}}), [])

    def test_a_group_importing_a_group_its_rule_forbids_fails(self):
        self.assertEqual(self.check(mods(peer=["mid"]), {"Base": {"Base"}}),
                         ["peer (Base) imports mid (Top): Base imports only Base"])

    def test_a_group_without_a_rule_imports_freely(self):
        self.assertEqual(self.check(mods(peer=["mid"]), {"Top": {"Base"}}), [])

    def test_the_rule_does_not_reach_across_layers(self):
        self.assertEqual(self.check(mods(mid=["low"]), {"Top": {"Top"}}), [])


class OutsideProgramCase(unittest.TestCase):
    """Only ``proc`` starts an outside program; only ``verbs`` imports by name at run time."""

    def outside(self, exceptions=(), **sources):
        mods = {name: module_view.scan(name, src, set(sources)) for name, src in sources.items()}
        return module_view.outside(mods, list(exceptions))

    def test_proc_may_start_one(self):
        self.assertEqual(self.outside(proc="import subprocess\nimport os\nos.kill(1, 0)\n"), [])

    def test_a_planted_subprocess_import_fails(self):
        self.assertEqual(self.outside(gate="def f():\n    import subprocess\n"),
                         ["gate starts an outside program (subprocess): only proc may"])

    def test_an_os_call_that_starts_a_program_is_caught(self):
        self.assertEqual(self.outside(gate="import os\nos.system('ls')\n", fleet="from os import execvp\n"),
                         ["fleet starts an outside program (os.execvp): only proc may",
                          "gate starts an outside program (os.system): only proc may"])

    def test_os_calls_that_start_nothing_pass(self):
        self.assertEqual(self.outside(gate="import os\nos.getpid()\nos.environ.get('X')\n"), [])

    def test_a_listed_module_passes(self):
        self.assertEqual(self.outside([("quiet", 3)], quiet="import subprocess\n"), [])

    def test_a_listed_module_that_no_longer_starts_one_fails(self):
        self.assertEqual(self.outside([("quiet", 3)], quiet="import proc\n", proc="import subprocess\n"),
                         ["OUTSIDE_EXCEPTIONS lists quiet, which no longer starts an outside program: delete it"])

    def test_importing_by_name_outside_verbs_fails(self):
        self.assertEqual(self.outside(verbs="import importlib\n", gate="m = __import__('x')\n"),
                         ["gate imports at run time (__import__): only verbs may"])

    def test_the_verbs_table_counts_as_imports(self):
        src = 'COMMANDS = {"state": "statecmd", "state set-status": "status", "x": "nowhere"}\n'
        mods = {name: module_view.scan(name, s, {"verbs", "statecmd", "status"})
                for name, s in {"verbs": src, "other": src}.items()}
        self.assertEqual(mods["verbs"].lazy, {"statecmd", "status"})
        self.assertEqual(mods["other"].lazy, set())

    def test_the_real_list_names_only_modules_that_start_one(self):
        mods = module_view.modules()
        for m, pr in module_view.OUTSIDE_EXCEPTIONS:
            self.assertTrue(mods[m].spawns, m)
            self.assertIn(pr, (2, 3))


class ImplementationViewCase(unittest.TestCase):
    """The implementation view: the repository's top level, the tree of bin/, what each test imports."""

    def test_repo_tree_must_match_the_tracked_top_level(self):
        listed = [name for name, _ in module_view.REPO_TREE]
        self.assertEqual(module_view.repo_tree_errors(listed), [])
        errs = module_view.repo_tree_errors([*listed[1:], "new/"])
        self.assertIn("new/ is tracked but not in REPO_TREE: say what it holds", errs)
        self.assertIn(f"REPO_TREE lists {listed[0]}, which is not tracked", errs)
        self.assertEqual(module_view.repo_tree_errors(None), [], "outside git there is nothing to check")

    def test_the_real_repository_matches_repo_tree(self):
        top = module_view.tracked_top()
        if top is None:
            self.skipTest("not a git checkout")
        self.assertEqual(module_view.repo_tree_errors(top), [])

    def test_each_test_file_lists_the_harness_modules_it_imports(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        bin_, tests = root / "bin", root / "tests"
        for rel in ("core/records/state.py", "commands/gates/gate.py"):
            (bin_ / rel).parent.mkdir(parents=True, exist_ok=True)
            (bin_ / rel).write_text("")
        tests.mkdir()
        (tests / "test_a.py").write_text("import unittest\nfrom core.records import state\n"
                                         "def f():\n    from commands.gates import gate\n")
        (tests / "test_b.py").write_text("import support\n")
        mods = module_view.modules(bin_)
        self.assertEqual(module_view.imports_by_test(mods, tests, bin_),
                         [("test_a.py", ["gate", "state"]), ("test_b.py", [])])

    def test_the_view_shows_every_group_folder_and_test(self):
        mods = module_view.modules()
        tests = module_view.imports_by_test(mods)
        text = module_view.implementation(mods, tests)
        for _, title, sub in module_view.GROUPS:
            with self.subTest(title):
                self.assertRegex(text, rf"── {sub}/ +{title}: ")
                self.assertIn(f"/{sub}/README.md)", text)
        for name, _ in tests:
            self.assertIn(f"| `{name}` |", text)
        for name, _ in module_view.REPO_TREE:
            self.assertIn(f"| `{name}` |", text)

    def test_check_fails_when_the_implementation_view_is_stale(self):
        stale = Path(tempfile.mkdtemp()) / "impl.md"
        self.addCleanup(shutil.rmtree, stale.parent)
        stale.write_text("old\n")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = module_view.main(["--check", "--impl-out", str(stale)])
        self.assertEqual(rc, 1)
        self.assertIn("impl.md is stale", err.getvalue())


if __name__ == "__main__":
    unittest.main()
