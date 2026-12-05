import copy
import json
import unittest
from tools.clio_simulator import FIXTURE, catalog_signals, demo_scenario, demo_text, replay, load_catalog


class SimulatorTests(unittest.TestCase):
    def setUp(self):
        self.signals = catalog_signals(FIXTURE)

    def sample(self, raw=10, module="Injection", signal="Injection:DEMO_COUNTER"):
        return replay(self.signals, {"synthetic": True, "events": [
            {"module": module, "kind": "sample", "signal": signal, "raw": raw}
        ]})[0]

    def test_strict_value(self):
        r = self.sample()
        self.assertEqual(r["status"], "synthetic_scalar")
        self.assertEqual(r["value"], "5.0")
        self.assertIs(r["qualified"], False)
        self.assertIs(r["synthetic"], True)

    def test_assumed_width_blocked(self):
        r = self.sample(module="ABS", signal="ABS:DEMO_COUNTER")
        self.assertEqual(r["status"], "unqualified_definition")
        self.assertIsNone(r["value"])

    def test_wrong_module(self):
        self.assertEqual(self.sample(module="ABS")["status"], "module_mismatch")

    def test_unknown(self):
        self.assertEqual(self.sample(signal="Injection:unknown")["status"], "unknown_signal")

    def test_bounds_and_types(self):
        for raw in (-1, 65536, True, 1.0, "1", None):
            with self.subTest(raw=raw):
                self.assertEqual(self.sample(raw)["status"], "invalid_scalar")

    def test_five_identities_and_four_faults(self):
        results = replay(self.signals, demo_scenario(self.signals, True))
        self.assertEqual(sum(r["status"] == "synthetic_identity" for r in results), 5)
        self.assertEqual([r["status"] for r in results[-4:]],
                         ["timeout", "disconnected", "malformed", "identity_mismatch"])
        self.assertTrue(all(r["value"] is None for r in results[-4:]))

    def test_no_stale_value(self):
        events = [{"module": "Injection", "kind": "sample",
                   "signal": "Injection:DEMO_COUNTER", "raw": 10},
                  {"module": "Injection", "kind": "fault", "fault": "timeout"}]
        rows = replay(self.signals, {"synthetic": True, "events": events})
        self.assertEqual(rows[0]["value"], "5.0")
        self.assertIsNone(rows[1]["value"])

    def test_only_synthetic(self):
        for marker in (False, 1, None):
            with self.assertRaises(ValueError):
                replay(self.signals, {"synthetic": marker, "events": []})

    def test_catalog_duplicates(self):
        fixture = copy.deepcopy(FIXTURE)
        fixture["signals"].append(fixture["signals"][0])
        with self.assertRaises(ValueError):
            catalog_signals(fixture)

    def test_catalog_duplicate_json_key(self):
        with self.assertRaises(ValueError):
            load_catalog('{"version":3,"version":3,"signals":[]}')

    def test_invalid_coefficient(self):
        self.signals["Injection:DEMO_COUNTER"]["divisor"] = "0"
        self.assertEqual(self.sample()["status"], "blocked_definition")

    def test_ambiguous_formula(self):
        d = self.signals["Injection:DEMO_COUNTER"]
        d.update(offset="2", divisor="3")
        self.assertEqual(self.sample()["status"], "blocked_definition")

    def test_demo_labels(self):
        output = demo_text(json.dumps(FIXTURE), True)
        self.assertIn("SYMULACJA", output)
        self.assertIn("qualified=false", output)
        self.assertIn("Brak kwalifikacji", output)
        self.assertIn("Utrata połączenia", output)

    def test_event_limit(self):
        with self.assertRaises(ValueError):
            replay(self.signals, {"synthetic": True, "events": [None] * 513})


if __name__ == "__main__":
    unittest.main()
