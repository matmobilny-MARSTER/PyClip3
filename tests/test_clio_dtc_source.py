import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from tools.clio_dtc_source import inventory, lookup, raw_id


class SourceDtcTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "definition.xml"

    def make(self, payload):
        raw = payload.encode("utf-8")
        self.path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def fixture(self):
        return self.make('<xml><Target xmlns="urn:demo"><Devices>'
                         '<Device DTC="10" Name="demo" FreezeFrame="context"/>'
                         '<Device DTC="11" Name="demo2" FreezeFrame="missing"/>'
                         '<Device DTC="12"/>'
                         '</Devices><Requests><Request Name="context"/></Requests></Target></xml>')

    def test_exact_hash_lookup(self):
        index = inventory(self.path, self.fixture())
        result = lookup(index, "10")
        self.assertEqual(result["status"], "source_record_found")
        self.assertTrue(result["record"]["context_reference_found"])
        self.assertFalse(result["identity_verified"])
        self.assertEqual(result["df_mapping"], "unverified")
        self.assertEqual(result["code_domain"], "ddt_raw_decimal")

    def test_missing_context(self):
        record = lookup(inventory(self.path, self.fixture()), "11")["record"]
        self.assertTrue(record["context_declared"])
        self.assertFalse(record["context_reference_found"])

    def test_missing_label(self):
        record = lookup(inventory(self.path, self.fixture()), "12")["record"]
        self.assertFalse(record["source_label_present"])

    def test_unknown_not_clear(self):
        result = lookup(inventory(self.path, self.fixture()), "99")
        self.assertEqual(result["status"], "not_in_definition")
        self.assertIsNone(result["record"])

    def test_other_hash_rejected(self):
        self.fixture()
        with self.assertRaises(ValueError):
            inventory(self.path, "0"*64)

    def test_duplicate_numeric_alias_rejected(self):
        digest = self.make('<xml><Devices><Device DTC="01"/><Device DTC="1"/></Devices></xml>')
        with self.assertRaises(ValueError):
            inventory(self.path, digest)

    def test_no_df_or_p_alias(self):
        for text in ("DF010", "P0010", "0x10", "-1", "65536", " 10", "", True, "１２"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    raw_id(text)

    def test_bounds(self):
        self.assertEqual(raw_id("0"), 0)
        self.assertEqual(raw_id("65535"), 65535)

    def test_ignore_unrelated_device(self):
        digest = self.make('<xml><Device DTC="4"/><Devices><Device DTC="5"/></Devices></xml>')
        self.assertEqual(set(inventory(self.path, digest)["records"]), {5})

    def test_dtd_rejected(self):
        digest = self.make('<!DOCTYPE xml [<!ENTITY x "a">]><xml/>')
        with self.assertRaises(ValueError):
            inventory(self.path, digest)
