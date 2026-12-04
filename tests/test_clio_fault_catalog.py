import unittest
from tools.clio_fault_catalog import describe_fault
from tools.clio_full_report import build_report
from tools.clio_view import sections
from test_clio_full_report import session

IDENTITY = {"family": "5NR", "program": "24", "vdiag": "04"}

class FaultCatalogTests(unittest.TestCase):
    def test_generic(self):
        self.assertIn("zapłonów", describe_fault("engine", "P0300")["label"])

    def test_df_exact(self):
        self.assertIn("temperatury cieczy", describe_fault("engine", "DF004", IDENTITY)["label"])

    def test_df_no_identity(self):
        self.assertIsNone(describe_fault("engine", "DF004"))

    def test_df_other_variant(self):
        self.assertIsNone(describe_fault("engine", "DF004", dict(IDENTITY, vdiag="05")))

    def test_df_other_program(self):
        self.assertIsNone(describe_fault("engine", "DF004", dict(IDENTITY, program="25")))

    def test_df_other_module(self):
        self.assertIsNone(describe_fault("uch", "DF004", IDENTITY))

    def test_unknown(self):
        self.assertIsNone(describe_fault("engine", "DF999", IDENTITY))

    def test_integrated(self):
        s = session()
        m = s["fault_inventory"]["modules"][0]
        m["identity"] = IDENTITY
        m["faults"] = [{"code": "DF004", "status": "stored"}]
        view = sections(build_report(s))
        self.assertIn("temperatury cieczy", " ".join(view["Usterki"]))

    def test_integrated_unknown(self):
        s = session()
        s["fault_inventory"]["modules"][0]["faults"] = [{"code": "DF004", "status": "stored"}]
        self.assertIn("Brak opisu", " ".join(sections(build_report(s))["Usterki"]))
