import unittest
from tools.elm_view import describe_capture

class ElmViewTests(unittest.TestCase):
    def test_no_data(self):
        self.assertIn("Brak danych", describe_capture("NO DATA\r>"))

    def test_bus_error(self):
        self.assertIn("Błąd magistrali", describe_capture("BUS ERROR\r>"))

    def test_hex_not_verified(self):
        result = describe_capture("AA 00\rBB 00\r>")
        self.assertIn("Liczba zapisanych ramek: 2", result)
        self.assertIn("nie potwierdzają tożsamości", result)

    def test_incomplete(self):
        self.assertIn("Niepełny zapis", describe_capture("AA"))

    def test_offline_label(self):
        self.assertIn("Analiza offline", describe_capture("OK\r>"))

    def test_oversized(self):
        with self.assertRaises(ValueError):
            describe_capture("A"*8193)

    def test_numeric_eobd_view(self):
        result = describe_capture("41 0C 0C 80>")
        self.assertIn("800.00 rpm", result)
        self.assertIn("niepotwierdzone", result)

    def test_no_decoding_multiple_sources(self):
        result = describe_capture("410C0C80\n410C0C81>")
        self.assertNotIn("rpm", result)
