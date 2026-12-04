import unittest
from tools.clio_compare import compare_sessions, comparison_text
from test_clio_full_report import session

class CompareTests(unittest.TestCase):
    def test_matched(self):
        old, new = session(), session()
        new["samples"][0]["value"] = 850
        row = compare_sessions(old, new)[0]
        self.assertEqual(row["delta_mean"], 50)
        self.assertEqual(row["state"], "matched")

    def test_missing_not_zero(self):
        old, new = session(), session()
        new["samples"] = []
        row = compare_sessions(old, new)[0]
        self.assertIsNone(row["delta_mean"])
        self.assertEqual(row["state"], "previous_only")

    def test_source_mismatch(self):
        old, new = session(), session()
        new["samples"][0]["source"] = "another"
        self.assertCountEqual([r["state"] for r in compare_sessions(old, new)], ["previous_only", "current_only"])

    def test_other_car(self):
        old, new = session(), session()
        new["fault_inventory"]["vehicle_id"] = "other"
        with self.assertRaises(ValueError):
            compare_sessions(old, new)

    def test_no_mixed_demo(self):
        old, new = session(), session()
        old["synthetic"] = True
        with self.assertRaises(ValueError):
            compare_sessions(old, new)

    def test_polish(self):
        self.assertIn("nie są rozpoznaniem usterki", comparison_text(session(), session()))
