import json
from pathlib import Path
import unittest
from tools.clio_full_report import build_report
from tools.clio_view import sections

class DemoSessionTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "demo" / "clio_session.json"
        self.session = json.loads(path.read_text(encoding="utf-8"))

    def test_explicit_synthetic(self):
        self.assertIs(self.session["synthetic"], True)
        self.assertEqual(self.session["fault_inventory"]["vehicle_id"], "DEMO-SYNTHETIC")
        self.assertTrue(all(s["source"] == "synthetic_demo" for s in self.session["samples"]))

    def test_all_sections_have_data(self):
        report = build_report(self.session, self.session["previous_fault_inventory"])
        self.assertEqual(len(report["parameters"]["series"]), 11)
        self.assertEqual(report["unlinked_samples"], 0)
        self.assertTrue(all(sections(report).values()))

    def test_absence_remains_unknown(self):
        report = build_report(self.session, self.session["previous_fault_inventory"])
        self.assertIn("ABS • SIM-ABS", " ".join(sections(report)["Sterowniki"]))
        self.assertIn("Brak odpowiedzi", " ".join(sections(report)["Sterowniki"]))
        self.assertIn("Coming Home: Niezweryfikowana", sections(report)["UCH"])
