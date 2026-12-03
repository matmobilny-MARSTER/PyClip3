import unittest
from tools.clio_full_report import build_report

def session():
    return {"schema_version": 1, "fault_inventory": {
        "schema_version": 1, "vehicle_id": "sim-clio", "modules": [
            {"module_id": "engine", "ecu_id": "sim-engine", "scan_state": "complete",
             "faults": [{"code": "P0300", "status": "stored"}]},
            {"module_id": "uch", "ecu_id": "sim-uch", "scan_state": "partial", "faults": []}
        ]}, "samples": [
            {"key": "engine_speed", "unit": "rpm", "value": 800, "quality": "valid",
             "source": "synthetic", "t_s": 0, "ecu_id": "sim-engine"}
        ], "uch_inventory": {"schema_version": 1, "ecu_id": "sim-uch",
            "scan_state": "partial", "family": "N2", "observations": [
                {"feature": "auto_lock", "status": "observed", "value": False,
                 "evidence": "synthetic"}
            ]}}

class FullReportTests(unittest.TestCase):
    def test_combined(self):
        r = build_report(session())
        self.assertTrue(r["read_only"])
        self.assertEqual(len(r["modules"]), 7)
        self.assertEqual(r["parameters"]["series"][0]["mean"], 800)
        self.assertIs(r["uch"]["features"][0]["value"], False)

    def test_not_scanned(self):
        r = build_report(session())
        abs_row = next(m for m in r["modules"] if m["module_id"] == "abs")
        self.assertEqual(abs_row["state"], "not_scanned")

    def test_unlinked(self):
        s = session()
        s["samples"][0]["ecu_id"] = "other"
        r = build_report(s)
        self.assertEqual(r["unlinked_samples"], 1)
        self.assertEqual(r["parameters"]["series"], [])

    def test_uch_mismatch(self):
        s = session()
        s["uch_inventory"]["ecu_id"] = "other"
        with self.assertRaises(ValueError):
            build_report(s)

    def test_history(self):
        s = session()
        r = build_report(s, s["fault_inventory"])
        self.assertEqual(r["fault_changes"]["events"][0]["event"], "unchanged")

    def test_missing_uch(self):
        s = session()
        del s["uch_inventory"]
        self.assertIsNone(build_report(s)["uch"])

    def test_bad_samples(self):
        s = session()
        s["samples"] = {}
        with self.assertRaises(ValueError):
            build_report(s)

    def test_no_response(self):
        s = session()
        s["fault_inventory"]["modules"][1]["scan_state"] = "no_response"
        with self.assertRaises(ValueError):
            build_report(s)
