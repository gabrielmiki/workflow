import datetime
from types import SimpleNamespace

from support import RepoCase

from core.tools import clock
from core.rules import gates
from core.records import state


class Ledger(RepoCase):
    def setUp(self):
        super().setUp()
        state.init(self.cfg, "T-1", "core", ["src/app/**"], ["AC-01"])

    def st(self):
        return state.read(self.cfg, "T-1")

    def test_keys_are_the_gate_names_and_a_typo_is_refused(self):
        self.assertEqual(gates.key(gates.G0_SCOPE), "G0-scope")
        self.assertEqual(gates.key(gates.MUTANT, "AC-01"), "mutant:AC-01")
        for bad in (("G0-Scope", None), ("mutant", None), ("G2", "AC-01"), ("RED", "AC-1")):
            with self.subTest(bad), self.assertRaises(gates.GateError):
                gates.key(*bad)
        with self.assertRaises(state.StateError):
            state.record_gate(self.cfg, "T-1", "g0", {"ok": True})
        self.assertEqual(self.st()["gates"], {})

    def test_record_then_last(self):
        state.record_gate(self.cfg, "T-1", "RED:AC-01", {"ok": True})
        self.assertTrue(gates.last(self.st(), gates.key(gates.RED, "AC-01"))["ok"])
        self.assertIsNone(gates.last(self.st(), gates.G2))

    def test_the_required_gates_follow_the_loop_and_the_runtime(self):
        self.assertEqual(gates.required(self.cfg, self.st()), ["G0", "G0-scope", "G0b", "G1", "G2"])
        self.assertEqual(gates.required(self.cfg, {"loop": "verify-only"}), ["G0", "G0-scope", "G1", "G2"])
        no_runtime = SimpleNamespace(raw={k: v for k, v in self.cfg.raw.items() if k != "runtime"})
        self.assertEqual(gates.required(no_runtime, self.st()), ["G0", "G0-scope", "G0b", "G2"])

    def test_every_gate_before_g2_says_how_to_run_it(self):
        for st in (self.st(), {"loop": "verify-only"}):
            with self.subTest(st.get("loop")):
                self.assertLessEqual(set(gates.prerequisites(self.cfg, st, gates.G2)), set(gates.RUN))

    def test_problems_name_a_missing_red_or_stale_run(self):
        self.assertEqual([c for c, _ in gates.problems(self.st(), gates.G2, None)], ["gate_not_run"])
        state.record_gate(self.cfg, "T-1", gates.G2, {"ok": False})
        self.assertEqual([c for c, _ in gates.problems(self.st(), gates.G2, None)], ["gate_red"])
        later = clock.now() + datetime.timedelta(minutes=5)
        self.assertEqual([c for c, _ in gates.problems(self.st(), gates.G2, later)], ["gate_red", "gate_stale"])
        state.record_gate(self.cfg, "T-1", gates.G2, {"ok": True})
        self.assertEqual(gates.problems(self.st(), gates.G2, clock.now() - datetime.timedelta(minutes=5)), [])
