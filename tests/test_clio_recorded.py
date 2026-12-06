import unittest
from tools.clio_recorded import payload_value, payload_report, torque_report, simulated_report, report_text
from tools.clio_clip_link import exact_topology_links

class RecordedTests(unittest.TestCase):
    def test_payloads(self):
        for payload,key,value in [("410C0C80","engine_speed",800),("410550","coolant_temperature",40),
                ("414230D4","battery_voltage",12.5),("410B64","manifold_pressure",100)]:
            k,u,v=payload_value(payload)
            self.assertEqual(k,key)
            self.assertAlmostEqual(v,value)
    def test_reject_unsupported(self):
        for text in ("410C00","410C000000","410C0000>","7E8 410C0000","420500","410400","410C0000\n410C0000"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                payload_value(text)
    def test_missing_not_zero(self):
        r=payload_report("time_s,payload\n0,410C0000\n1,NO DATA\n2,410C0C80\n")
        self.assertEqual(r["parameters"]["series"][0]["count"],2)
        self.assertEqual(r["parameters"]["series"][0]["mean"],400)
        self.assertEqual(r["import_rejected"],{"invalid_payload_row":1})
    def test_torque_privacy_and_units(self):
        text="GPS Time, Device Time,Longitude,Latitude,Engine RPM(rpm),Engine Coolant Temperature(°F)\n"
        text+="ignored,06-Dec-2026 10:00:00.000,18.1,53.0,800,104\n"
        text+="ignored,06-Dec-2026 10:00:01.000,18.2,53.1,-,122\n"
        report=torque_report(text)
        rpm=next(x for x in report["parameters"]["series"] if x["key"]=="engine_speed")
        temp=next(x for x in report["parameters"]["series"] if x["key"]=="coolant_temperature")
        self.assertEqual(rpm["count"],1)
        self.assertAlmostEqual(temp["mean"],45)
        self.assertNotIn("18.1",str(report))
        self.assertNotIn("53.0",str(report))
    def test_time_reversal(self):
        report=torque_report("Device Time,Engine RPM(rpm)\n2026-12-06T10:00:01,100\n2026-12-06T10:00:00,200\n")
        self.assertEqual(report["import_rejected"]["time_reversal"],1)
    def test_duplicate_columns(self):
        with self.assertRaises(ValueError):
            torque_report("Device Time,Engine RPM(rpm),Engine RPM(rpm)\n")
    def test_synthetic_distinct(self):
        r=simulated_report()
        self.assertTrue(r["synthetic"])
        self.assertFalse(r["physical_ecu_confirmed"])
        self.assertIn("SYMULACJA",report_text(r))
    def test_exact_links(self):
        t=b'<Vehicle TCOM="67" vehTypeCode="X65"><EcuKind><EcuRef name="a" doc="d"/><EcuRef name="b" doc=""/><EcuRef name="c" doc="z"/><EcuRef name="missing" doc="q"/></EcuKind></Vehicle>'
        u=b'<Ecus><EcuData name="a" doc="d"/><EcuData name="b"/><EcuData name="b"/><EcuData name="c" doc="other"/></Ecus>'
        r=exact_topology_links(t,u)
        self.assertEqual((r["unique_matches"],r["ambiguous_matches"],r["unmatched"]),(1,1,2))
        self.assertEqual(r["linked_document_ids"],1)
        self.assertFalse(r["document_contents_mapped"])
    def test_wrong_platform(self):
        with self.assertRaises(ValueError):
            exact_topology_links(b'<Vehicle TCOM="67" vehTypeCode="X95"/>',b'<Ecus/>')
