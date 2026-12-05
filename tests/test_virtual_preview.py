import json
import tempfile
import unittest
from tools.virtual_session import make_virtual_session, SCENARIOS
from tools.clio_full_report import build_report
from tools.clio_view import sections
from tools.clio_storage import decode_session, save_last

class VirtualPreviewTests(unittest.TestCase):
    def report(self, scenario):
        session = decode_session(json.dumps(make_virtual_session(scenario)))
        self.assertIs(session["synthetic"], True)
        return session, build_report(session)

    def test_idle_and_driving_parameters(self):
        for scenario, rpm, speed, temp in [("idle",800,0,85),("driving",2400,50,90)]:
            with self.subTest(scenario=scenario):
                _, r = self.report(scenario)
                actual = {s["key"]:s["mean"] for s in r["parameters"]["series"]}
                self.assertEqual(actual, {"engine_speed":rpm,"vehicle_speed":speed,"coolant_temperature":temp})
                self.assertEqual(r["unlinked_samples"], 0)
                self.assertIn("Prędkość", " ".join(sections(r)["Parametry"]))

    def test_fault_visible(self):
        _, r = self.report("fault")
        self.assertIn("P0130", " ".join(sections(r)["Usterki"]))
        self.assertNotIn("P0300", " ".join(sections(r)["Usterki"]))

    def test_failures_never_show_fake_measurements(self):
        for scenario in ("no-data", "bus-error"):
            with self.subTest(scenario=scenario):
                _, r = self.report(scenario)
                self.assertEqual(r["parameters"]["series"], [])
                self.assertEqual(r["modules"][0]["records"][0]["scan_state"], "no_response")
                self.assertIn("Brak odpowiedzi", " ".join(sections(r)["Sterowniki"]))

    def test_no_other_module_claimed(self):
        for scenario in SCENARIOS:
            _, r = self.report(scenario)
            self.assertTrue(all(not m["records"] for m in r["modules"][1:]))

    def test_simulation_cannot_overwrite_saved_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            for scenario in SCENARIOS:
                with self.assertRaises(ValueError):
                    save_last(tmp, make_virtual_session(scenario))

    def test_unknown_scenario(self):
        with self.assertRaises(ValueError):
            make_virtual_session("unknown")
