"""tools/module_view.py: the harness keeps to its layers (ADR-0004), and docs/architecture.md matches its imports.

Run from the repository root: ``python3 -m unittest discover -s tests``.
"""

import contextlib
import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import module_view  # noqa: E402
from module_view import Module  # noqa: E402

LAYERS = [("L0", "0 Low", ["low"]), ("L1", "1 Mid", ["mid", "peer"]), ("L2", "2 High", ["high"])]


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

    def test_every_exception_names_a_move_or_none(self):
        for a, b, move in module_view.EXCEPTIONS:
            self.assertIn(move, (None, *range(1, 11)), f"{a} → {b}")


class CheckCase(unittest.TestCase):
    def check(self, m, exceptions=()):
        return module_view.check(m, LAYERS, list(exceptions))

    def test_downward_and_acyclic_same_layer_imports_pass(self):
        self.assertEqual(self.check(mods(high=["mid", "low"], mid=["low", "peer"])), [])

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
        down = self.check(mods(high=["low"]), [("high", "low", None)])
        no_cycle = self.check(mods(mid=["peer"]), [("mid", "peer", 7)])
        for errs, (a, b) in ((down, ("high", "low")), (no_cycle, ("mid", "peer"))):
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


if __name__ == "__main__":
    unittest.main()
