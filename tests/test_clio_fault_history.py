import unittest
from tools.clio_fault_history import compare

def report(faults=(), state="complete", ecu="sim-5nr", vehicle="local-clio"):
    return {"schema_version": 1, "vehicle_id": vehicle, "modules": [
        {"module_id": "engine", "ecu_id": ecu, "scan_state": state,
         "faults": [{"code": c, "status": s} for c, s in faults]}
    ]}

class FaultHistoryTests(unittest.TestCase):
    def events(self, a, b):
        return [r["event"] for r in compare(a, b)["events"]]

    def test_new(self):
        self.assertEqual(self.events(report(), report([("P0300", "present")])), ["newly_observed"])

    def test_status(self):
        self.assertEqual(self.events(report([("DF001", "stored")]), report([("DF001", "present")])), ["status_changed"])

    def test_no_response_not_resolved(self):
        self.assertEqual(self.events(report([("DF001", "stored")]), report(state="no_response")), ["current_unverified"])

    def test_partial_not_resolved(self):
        self.assertEqual(self.events(report([("DF001", "stored")]), report(state="partial")), ["current_unverified"])

    def test_complete_absence(self):
        self.assertEqual(self.events(report([("DF001", "stored")]), report()), ["not_observed"])

    def test_incomplete_previous(self):
        self.assertEqual(self.events(report(state="partial"), report([("DF001", "stored")])), ["previously_unverified"])

    def test_ecu_changed(self):
        self.assertCountEqual(self.events(report([("DF001", "stored")]), report([("DF001", "stored")], ecu="another")), ["current_unverified", "previously_unverified"])

    def test_vehicle_mismatch(self):
        with self.assertRaises(ValueError):
            compare(report(), report(vehicle="different"))

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            compare(report([("DF001", "stored"), ("DF001", "present")]), report())

    def test_invalid_code(self):
        with self.assertRaises(ValueError):
            compare(report([("bad", "stored")]), report())

    def test_no_response_with_faults(self):
        with self.assertRaises(ValueError):
            compare(report([("DF001", "stored")], state="no_response"), report())

    def test_empty(self):
        self.assertEqual(self.events(report(), report()), [])
