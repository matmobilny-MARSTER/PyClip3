import unittest
from tools.clio_view import sections
from tools.clio_full_report import build_report
from test_clio_full_report import session

class ViewTests(unittest.TestCase):
    def test_sections(self):
        view = sections(build_report(session()))
        self.assertIn("ABS: nie badano", view["Sterowniki"])
        self.assertIn("P0300", " ".join(view["Usterki"]))
        self.assertIn("800.00 rpm", " ".join(view["Parametry"]))
        self.assertIn("Automatyczne ryglowanie drzwi: Nieaktywna", view["UCH"])
        self.assertIn("Coming Home: Niezweryfikowana", view["UCH"])

    def test_missing_uch_and_history(self):
        s = session()
        del s["uch_inventory"]
        view = sections(build_report(s))
        self.assertEqual(view["UCH"], [])
        self.assertEqual(view["Historia"], [])

    def test_history(self):
        s = session()
        view = sections(build_report(s, s["fault_inventory"]))
        self.assertIn("Bez zmiany", " ".join(view["Historia"]))
