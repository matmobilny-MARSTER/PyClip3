import json
from pathlib import Path
import unittest
from tools.clio_fault_catalog import describe_fault, DF_5NR_24_04
from tools.clio_uch_inventory import build_inventory

class BB0WProfileTests(unittest.TestCase):
    def test_profile_candidates_not_confirmed(self):
        profile = json.loads((Path(__file__).resolve().parents[1] / "profiles" / "clio_ii_2003_d4f.json").read_text(encoding="utf-8"))
        v = profile["vehicle"]
        self.assertEqual(v["type_code"], "BB0W")
        self.assertCountEqual(v["engine_variant_candidates"], ["D4F 712", "D4F 706"])
        self.assertFalse(v["factory_equipment_confirmed"])
        self.assertIsNone(v["ecu_vdiag"])
        self.assertTrue(v["identification_required"])
        self.assertTrue(profile["diagnostics"]["read_only"])
        self.assertFalse(profile["diagnostics"]["write_commands_enabled"])

    def test_expanded_catalog(self):
        identity = dict(family="5NR", program="24", vdiag="04")
        self.assertEqual(len(DF_5NR_24_04), 17)
        for code in ("DF006", "DF010", "DF014", "DF062", "DF064", "DF076", "DF084", "DF085", "DF086", "DF087", "DF102", "DF106"):
            self.assertIsNotNone(describe_fault("engine", code, identity))
            self.assertIsNone(describe_fault("engine", code))
            self.assertIsNone(describe_fault("engine", code, dict(identity, vdiag="05")))

    def test_documented_equipment_remains_unknown(self):
        report = build_inventory(dict(schema_version=1, ecu_id="sim-uch", family="N3", scan_state="partial", observations=[]))
        rows = {r["feature"]:r for r in report["features"]}
        for key in ("rear_wiper_reverse", "automatic_headlamps", "headlamp_washers", "daytime_lights"):
            self.assertTrue(rows[key]["catalog_status"].startswith("documented_"))
            self.assertEqual(rows[key]["status"], "unknown")
            self.assertIsNone(rows[key]["value"])
            self.assertTrue(rows[key]["catalog_source"])
        self.assertTrue(report["read_only"])
