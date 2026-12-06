import tempfile
import unittest
from pathlib import Path
from tools.clio_db_catalog import inventory, catalog_text, AUDIT_GROUPS, match_identity

class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.index = self.root / "eculist.xml"

    def run_index(self, content):
        self.index.write_text(content, encoding="utf-8")
        return inventory(self.root, self.index)

    def test_explicit_project_and_dedup(self):
        data = "<ECU><Data/><Device DTC=\"ABCD\"/><Device/><Request/></ECU>"
        for name in ("a.xml", "b.xml", "X65.xml"):
            (self.root / name).write_text(data)
        result = self.run_index('<Root><Target href="a.xml"><Projects><X65/></Projects></Target>'
                                '<Target href="b.xml"><Projects><Project name="X65"/></Projects></Target>'
                                '<Target href="X65.xml"><Projects><X95/></Projects></Target></Root>')
        self.assertEqual(result["explicit_x65_targets"], 2)
        self.assertEqual(len(result["unique_files"]), 1)
        self.assertEqual(result["unique_files"][0]["xml_elements"], {"data":1,"dtc":1,"request":1,"autoident":0,"scaled":0,"list":0})
        self.assertEqual(result["vehicle_match"], "unverified")

    def test_missing_and_escape(self):
        result = self.run_index('<Root><Target href="../outside.xml"><Projects><X65/></Projects></Target>'
                                '<Target href="missing.xml"><Project>X65</Project></Target></Root>')
        self.assertEqual(result["unreadable_targets"], 2)
        self.assertEqual(result["unique_files"], [])

    def test_dtd_rejected(self):
        with self.assertRaises(ValueError):
            self.run_index('<!DOCTYPE Root [<!ENTITY x "x">]><Root><Target/></Root>')

    def test_exact_identity_requires_all_fields_and_cross_source_agreement(self):
        ident = {"DiagVersion":"24","Supplier":"037","Soft":"ABCD","Version":"1000"}
        xml = '<AutoIdent DiagVersion="24" Supplier="037" Soft="ABCD" Version="1000"/>'
        (self.root / "a.xml").write_text("<ECU>" + xml + "</ECU>")
        (self.root / "b.xml").write_text("<ECU><Data/></ECU>")
        result = self.run_index('<Root><Target href="a.xml"><Projects><x65/></Projects>' + xml
                                + '</Target><Target href="b.xml"><Projects><x65/></Projects>'
                                + xml + '</Target></Root>')
        self.assertEqual(match_identity(result, ident)["status"], "unique_candidate")
        self.assertEqual(match_identity(result, {"DiagVersion":"24"})["status"], "incomplete_or_invalid")
        self.assertEqual(match_identity(result, dict(ident, Version="9999"))["status"], "unmatched")
        result["unreadable_targets"] = 1
        self.assertEqual(match_identity(result, ident)["status"], "incomplete_catalog")

    def test_ambiguous_distinct_definitions(self):
        xml = '<AutoIdent DiagVersion="24" Supplier="037" Soft="ABCD" Version="1000"/>'
        (self.root / "a.xml").write_text("<ECU>" + xml + "</ECU>")
        (self.root / "b.xml").write_text("<ECU><Data/>" + xml + "</ECU>")
        result = self.run_index('<Root><Target href="a.xml"><Projects><x65/></Projects>' + xml
                                + '</Target><Target href="b.xml"><Projects><x65/></Projects>'
                                + xml + '</Target></Root>')
        found = match_identity(result, {"DiagVersion":"24","Supplier":"037","Soft":"ABCD","Version":"1000"})
        self.assertEqual(found["status"], "ambiguous")
        self.assertEqual(len(found["candidates"]), 2)

    def test_audit_totals(self):
        self.assertEqual(tuple(sum(row[i] for row in AUDIT_GROUPS) for i in (1,2,3)),
                         (64,33010,1657))
        self.assertIn("niepotwierdzone", catalog_text())

if __name__ == "__main__":
    unittest.main()
