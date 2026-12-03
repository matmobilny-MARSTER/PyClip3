import unittest
from tools.elm_capture import classify_capture

class ElmCaptureTests(unittest.TestCase):
    def test_hex_not_verified(self):
        self.assertEqual(classify_capture("AA 00 FF\r>"),
                         {"status": "unverified_hex", "frames": ["AA00FF"]})

    def test_no_data(self):
        self.assertEqual(classify_capture("SEARCHING...\rNO DATA\r>")["status"], "no_data")

    def test_incomplete(self):
        self.assertEqual(classify_capture("AA00")["status"], "incomplete_or_multiple")

    def test_multiple(self):
        self.assertEqual(classify_capture("AA00>BB00>")["status"], "incomplete_or_multiple")

    def test_conflict(self):
        self.assertEqual(classify_capture("AA00\rNO DATA\r>")["status"], "ambiguous")

    def test_unknown_text(self):
        self.assertEqual(classify_capture("unknown banner\r>")["status"], "ambiguous")

    def test_empty(self):
        self.assertEqual(classify_capture("\r>")["status"], "empty")

    def test_bus_error(self):
        self.assertEqual(classify_capture("BUS ERROR\r>")["status"], "bus_error")

    def test_odd_hex(self):
        self.assertEqual(classify_capture("ABC\r>")["status"], "ambiguous")

    def test_size_bound(self):
        with self.assertRaises(ValueError):
            classify_capture("A"*8193)

    def test_control_character(self):
        with self.assertRaises(ValueError):
            classify_capture("AA\x00>")
