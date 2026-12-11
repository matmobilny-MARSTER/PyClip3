import hashlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from tools.clio_clip_legacy import parse_faults, inventory, coverage

S = "[GENERAL]\n[DEFAUTS]\nD001 : Lib=100 : Ctxt=P001 : CtxtMemo= : MR=DF001\n[ETATS]\nignored\n"

class LegacyFaultTests(unittest.TestCase):
    def test_explicit_code(self):
        row = parse_faults(S)["D001"]
        self.assertEqual(row["df"], "DF001")
        self.assertEqual(row["label_key"], "100")
        self.assertTrue(row["context_declared"])
        self.assertFalse(row["stored_context_declared"])

    def test_different_domains(self):
        self.assertEqual(parse_faults(S.replace("DF001", "DF091"))["D001"]["df"], "DF091")

    def test_no_inferred_code(self):
        with self.assertRaises(ValueError):
            parse_faults(S.replace("MR=DF001", "MR="))

    def test_duplicate_key(self):
        with self.assertRaises(ValueError):
            parse_faults(S.replace("Lib=100", "Lib=100 : Lib=101"))

    def test_duplicate_df(self):
        with self.assertRaises(ValueError):
            parse_faults(S.replace("[ETATS]", "D002 : Lib=101 : MR=DF001\n[ETATS]"))

    def test_duplicate_section(self):
        with self.assertRaises(ValueError):
            parse_faults(S + "[DEFAUTS]\n")

    def test_missing_section(self):
        with self.assertRaises(ValueError):
            parse_faults("[ETATS]\n")

    def test_coverage_no_text_export(self):
        index = {"records": parse_faults(S)}
        self.assertEqual(coverage(index, {"100": "synthetic label"}), {"D001": {"df": "DF001", "label_available": True}})
        self.assertFalse(coverage(index, {"100": " "})["D001"]["label_available"])
        self.assertFalse(coverage(index, {})["D001"]["label_available"])

    def test_hash(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "test.v01"
            p.write_bytes(S.encode("cp1252"))
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertFalse(inventory(p, digest)["physical_identity_verified"])
            with self.assertRaises(ValueError):
                inventory(p, "0"*64)

    def test_limit(self):
        with self.assertRaises(ValueError):
            parse_faults("x" * (2*1024*1024+1))
