"""WF-178 reproduction: an arbiter that reads nothing is recorded as advice."""
import sys, unittest
from test_lenses import Arbiter

class Repro(Arbiter):
    def test_blind_arbiter_is_not_advice(self):
        self.enable()
        code, out = self.ask()
        detail = self.pause()["detail"]
        print("\nexit", code, "| recorded keys:", sorted(detail), "| status:", detail.get("arbiter_status"))
        print("printed:", [l for l in out.splitlines() if l.startswith(("Arbiter", "No arbiter"))])
        self.assertNotIn("arbiter", detail)
        self.assertEqual(detail.get("arbiter_status"), "unavailable")

if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], "Repro.test_blind_arbiter_is_not_advice"], verbosity=1)
