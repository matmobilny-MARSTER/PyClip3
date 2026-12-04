import unittest
from tools.clio_x65_replay import SCENARIOS, replay, replay_text, catalog_text

class ReplayTest(unittest.TestCase):
    def states(self, scenario):
        report = replay(scenario)
        self.assertTrue(report["synthetic"])
        self.assertFalse(report["vehicle_connected"])
        self.assertFalse(report["activation_allowed"])
        self.assertEqual(len(report["rows"]), 5)
        for row in report["rows"]:
            self.assertTrue(row["synthetic"])
            self.assertFalse(row["activation_allowed"])
            self.assertFalse(row["fault_catalog_verified"])
        return {r["module"]: r["state"] for r in report["rows"]}

    def test_nominal(self):
        self.assertEqual(set(self.states("nominal").values()), {"matched_fixture"})

    def test_timeout(self):
        self.assertEqual(self.states("timeout")["abs"], "no_response")

    def test_wrong_version(self):
        self.assertEqual(self.states("wrong_version")["uch"], "mismatch")

    def test_wrong_program(self):
        self.assertEqual(self.states("wrong_program")["engine"], "mismatch")

    def test_truncated(self):
        self.assertEqual(self.states("truncated")["airbag"], "invalid_response")

    def test_unknown_address(self):
        self.assertEqual(self.states("unknown_address")["eps"], "invalid_response")

    def test_single_fault(self):
        for scenario in SCENARIOS[1:]:
            self.assertEqual(list(self.states(scenario).values()).count("matched_fixture"), 4)

    def test_unknown_scenario(self):
        with self.assertRaises(ValueError):
            replay("write")

    def test_catalog(self):
        for label in ("5NR", "ABS8", "UCH", "AIRBAG", "EPS", "25/04"):
            self.assertIn(label, catalog_text())
        self.assertIn("nie jest aktywowana", catalog_text())

    def test_replay_labels(self):
        for scenario in SCENARIOS:
            self.assertIn("SYMULACJA", replay_text(scenario))
            self.assertIn("Nie jest to wynik diagnostyki pojazdu", replay_text(scenario))

if __name__ == "__main__":
    unittest.main()
