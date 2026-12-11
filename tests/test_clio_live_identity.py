import io
import unittest
import zipfile
from tools.clio_live_identity import PROFILE, decode_identity, audit_database, audit_log

def response(part, vdiag, engine_program=None):
    data = bytes.fromhex("6180" + part + vdiag) + bytes(18)
    if engine_program is not None:
        data = data[:17] + bytes.fromhex(engine_program) + data[18:]
    return data.hex(" ").upper()

class LiveIdentityTest(unittest.TestCase):
    def test_reference_matches(self):
        for addr, (module, eid, doc, part, vdiag, status) in PROFILE.items():
            with self.subTest(addr=addr):
                row = decode_identity(addr, response(part, vdiag, "25" if module == "engine" else None))
                self.assertTrue(row["matched"])
                self.assertEqual(row["profile_id"], eid)
                self.assertEqual(row["evidence"], status)
                self.assertFalse(row["fault_catalog_verified"])

    def test_wrong_program_not_matched(self):
        row = decode_identity("7A", response("8200262885", "04", "24"))
        self.assertFalse(row["matched"])
        self.assertIsNone(row["profile_id"])

    def test_wrong_part_and_version(self):
        self.assertFalse(decode_identity("01", response("7701055399", "18"))["matched"])
        self.assertFalse(decode_identity("01", response("7701055398", "19"))["matched"])

    def test_malformed(self):
        for item in (None, "61 80", "7F 81 11", "zz", "6180FFFFFFFFFF04", " " * 1025):
            self.assertIsNone(decode_identity("7A", item))
        self.assertIsNone(decode_identity("99", response("8200262885", "04", "25")))

    def test_dedup_and_address(self):
        a = response("8200262885", "04", "25")
        b = response("8200061924", "04")
        rows = audit_log(f"{a}\n#check: 37 Addr:7A Protocol: test\n>[1]2180\n{a}\n{a}\n#check: 508 Addr:04 Protocol: test\n>[2]2180\n{b}")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["evidence"], "response_only")

    def test_identity_data_requires_request_provenance(self):
        value = response("8200262885", "04", "25")
        prefix = "#check: 37 Addr:7A Protocol: test\n"
        for lines in (value, f">[1]217F\n{value}", f">[1]2180\nNO DATA\n{value}",
                      f">[1]2180\n{value[:-3]}"):
            self.assertEqual(audit_log(prefix + lines), [])

    def test_missing_refs_and_wrong_doc(self):
        xml = '<Ecus><EcuData name="37" doc="NJE_X65PH2_0025_04_A"><ModelId/><OptimizerId/></EcuData><EcuData name="5002" doc="other"><ModelId>x</ModelId><OptimizerId>y</OptimizerId></EcuData></Ecus>'
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("EcuRenault/Uces.xml", xml)
        rows = {r["module"]: r for r in audit_database(buf)}
        self.assertEqual(rows["engine"]["definition_matches"], 1)
        self.assertEqual(rows["uch"]["definition_matches"], 0)
        self.assertTrue(all(r["state"] == "unresolved_definition" for r in rows.values()))

    def test_reject_dtd(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("EcuRenault/Uces.xml", '<!DOCTYPE Ecus [<!ENTITY x "test">]><Ecus/>')
        with self.assertRaises(ValueError):
            audit_database(buf)

if __name__ == "__main__":
    unittest.main()
