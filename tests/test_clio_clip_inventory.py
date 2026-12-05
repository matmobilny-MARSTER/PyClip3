import tempfile
import unittest
from pathlib import Path
from tools.clio_clip_inventory import cab_preflight, extracted_inventory, filename_candidate

class ClipInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
    def write(self, name, data):
        (self.root / name).write_bytes(data)
    def test_cab_complete(self):
        for name in ("data1.cab","data1.hdr","data2.cab"):
            self.write(name, b"ISc(test")
        result = cab_preflight(self.root)
        self.assertTrue(result["all_present_with_signature"])
        self.assertFalse(result["extracted"])
    def test_cab_missing_and_bad_signature(self):
        self.write("data1.cab", b"MSCF")
        result = cab_preflight(self.root)
        self.assertFalse(result["all_present_with_signature"])
        self.assertEqual(result["files"]["data1.cab"]["status"],"invalid_signature")
        self.assertEqual(result["files"]["data2.cab"]["status"],"missing_or_unreadable")
    def test_filename_exactness(self):
        self.assertIsNotNone(filename_candidate("UCHX65P2.INI"))
        self.assertIsNotNone(filename_candidate("TCOM_067.Xml"))
        self.assertIsNone(filename_candidate("X650.xml"))
        self.assertIsNone(filename_candidate("TCOM_0670.xml"))
    def test_explicit_and_dedup(self):
        data = b"<Root><Project name='X65'/></Root>"
        self.write("a.xml", data)
        self.write("X65.xml", data)
        self.write("X650.xml", b"<Root/>")
        self.write("TCOM_067.Xml", b"<Root/>")
        self.write("UCHX65P2.INI", b"[fixture]")
        result = extracted_inventory(self.root)
        self.assertEqual(len(result["unique_candidates"]),3)
        row = next(x for x in result["unique_candidates"] if x["explicit_x65_xml"])
        self.assertEqual(row["copies"],2)
        self.assertEqual(row["filename_evidence"],["platform_filename"])
        self.assertEqual(result["vehicle_match"],"unverified")
    def test_invalid_xml(self):
        self.write("X65.xml",b"<!DOCTYPE root><root/>")
        result = extracted_inventory(self.root)
        self.assertEqual(result["unreadable_xml_or_ini"],1)
        self.assertEqual(result["unique_candidates"],[])
    def test_skip_symlink(self):
        self.write("real.xml",b"<root/>")
        (self.root/"X65.xml").symlink_to(self.root/"real.xml")
        result = extracted_inventory(self.root)
        self.assertEqual(result["skipped_nonregular"],1)
        self.assertEqual(result["unique_candidates"],[])
