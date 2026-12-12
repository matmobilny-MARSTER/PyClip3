import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.definition_catalog import DefinitionLibrary, import_ddt

# Synthetic XML fixture, not sourced from a vehicle or proprietary database.
XML = b"""<ECU xmlns="urn:example"><Requests><Request Name="Example"/></Requests>
<Datas><Data Name="Sample temperature"><Bits Count="8"/>
<Scaled Unit="C" Step="1" Offset="-10" DivideBy="1"/></Data></Datas></ECU>"""


class DefinitionMetadataTests(unittest.TestCase):
    def test_import_metadata(self):
        row = import_ddt(XML)
        self.assertEqual(row["schema"], 2)
        self.assertEqual(row["names"], ["Example"])
        self.assertEqual(row["sections"]["Data"], 1)
        self.assertEqual(row["parameters"][0]["metadata"]["Unit"], "C")
        self.assertEqual(row["parameters"][0]["metadata"]["Offset"], "-10")

    def test_upgrade_persistence_and_search(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "definitions"
            folder.mkdir()
            digest = hashlib.sha256(XML).hexdigest()
            (folder / (digest + ".json")).write_text(json.dumps({
                "source": "DDT XML", "sha256": digest, "names": ["Example"]
            }), encoding="utf-8")
            lib = DefinitionLibrary(directory)
            self.assertTrue(lib.add(XML))
            self.assertFalse(lib.add(XML))
            restored = DefinitionLibrary(directory)
            self.assertEqual(restored.count, 1)
            result = restored.search_parameters("TEMPERATURE")
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0][1], digest)
            self.assertEqual(result[0][2]["Unit"], "C")
            self.assertEqual(restored.search_parameters("", limit=0), [])

    def test_reject_dtd(self):
        with self.assertRaises(ValueError):
            import_ddt(b'<!DOCTYPE ECU [<!ENTITY x "x">]>' + XML)


if __name__ == "__main__":
    unittest.main()
