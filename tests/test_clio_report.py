import unittest
from tools.clio_report import summarize

def sample(t=0, value=80, **changes):
    row = dict(key="coolant_temperature", unit="°C", value=value,
               quality="valid", t_s=t, source="fixture", ecu_id="simulated")
    row.update(changes)
    return row

class ClioReportTests(unittest.TestCase):
    def test_summary(self):
        r = summarize([sample(2, 90), sample(0, 80)])
        s = r["series"][0]
        self.assertEqual((s["count"], s["mean"], s["delta"], s["duration_s"]), (2, 85, 10, 2))

    def test_missing_is_not_zero(self):
        r = summarize([sample(value=None), sample(1, 0)])
        self.assertEqual(r["series"][0]["count"], 1)
        self.assertEqual(r["series"][0]["mean"], 0)
        self.assertEqual(r["rejected"]["invalid_sample"], 1)

    def test_quality_and_nonfinite(self):
        r = summarize([sample(quality="stale"), sample(value=float("nan")), sample(value=True)])
        self.assertEqual(r["series"], [])
        self.assertEqual(r["rejected"]["invalid_sample"], 3)

    def test_units_and_time(self):
        r = summarize([sample(unit="F"), sample(t=-1)])
        self.assertEqual(r["rejected"], {"unit_mismatch": 1, "invalid_time": 1})

    def test_provenance_separation(self):
        r = summarize([sample(), sample(ecu_id="second"), sample(source="other")])
        self.assertEqual(len(r["series"]), 3)

    def test_conflicting_duplicates(self):
        r = summarize([sample(0, 80), sample(0, 81), sample(1, 90), sample(1, 90)])
        self.assertEqual(r["series"][0]["count"], 1)
        self.assertEqual(r["rejected"]["conflicting_timestamp"], 2)

    def test_empty(self):
        self.assertEqual(summarize([])["series"], [])

    def test_malformed(self):
        r = summarize([None, sample(key=[]), sample(ecu_id=None)])
        self.assertEqual(r["rejected"], {"invalid_row":1, "unknown_parameter":1, "missing_provenance":1})
