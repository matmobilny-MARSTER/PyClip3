import unittest
from tools.clio_eobd_payload import decode_capture, describe_pid, SUPPORTED

class EobdPayloadTest(unittest.TestCase):
    def test_numeric(self):
        cases = [
            ("41 04 FF", 100), ("41 05 7B", 83), ("41 06 80", 0),
            ("41 07 70", -12.5), ("41 0B 64", 100), ("41 0C 0C 80", 800),
            ("41 0D 00", 0), ("41 0E 80", 0), ("41 0F 3C", 20),
            ("41 11 00", 0), ("41 14 64 80", 0.5), ("41 15 C8 FF", 1.0)
        ]
        for frame, expected in cases:
            with self.subTest(frame=frame):
                result = decode_capture(frame+">")
                self.assertEqual(result["state"], "decoded")
                self.assertAlmostEqual(result["values"][0]["value"], expected)
                self.assertTrue(result["read_only"])

    def test_raw_status(self):
        for frame, expected in [("410180000000", "80000000"), ("41030200","0200"),
                                ("411303","03"), ("411C06","06")]:
            result = decode_capture(frame+">")
            self.assertEqual(result["state"], "raw_status")
            self.assertEqual(result["raw"], expected)
            self.assertNotIn("values", result)

    def test_oxygen_trim_unavailable(self):
        result = decode_capture("411464FF>")
        self.assertFalse(result["trim_available"])
        self.assertEqual(len(result["values"]), 1)

    def test_strict_length(self):
        for frame in ("410C00>", "410C000000>", "4105>", "411464>", "4101000000>"):
            self.assertEqual(decode_capture(frame)["state"], "invalid_length")

    def test_invalid_or_multiple(self):
        cases = {"NO DATA>":"adapter_status", "410C0C80":"adapter_status",
                 "410C0C80\n410C0C80>":"ambiguous", "7F0112>":"unsupported_frame",
                 "4100FFFFFFFF>":"unsupported_pid", "010C>":"unsupported_frame",
                 "486B10410C0C80FF>":"unsupported_frame", "410C0C80>OK>":"adapter_status"}
        for frame, state in cases.items():
            self.assertEqual(decode_capture(frame)["state"], state)

    def test_profile_inventory(self):
        self.assertEqual(SUPPORTED, {1,3,4,5,6,7,11,12,13,14,15,17,19,20,21,28})

    def test_view(self):
        self.assertIn("800.00 rpm", describe_pid("410C0C80>"))
        self.assertIn("niepotwierdzone", describe_pid("410C0C80>"))
        self.assertIn("niedostępna", describe_pid("411464FF>"))
        self.assertIn("Surowy status", describe_pid("411C06>"))

if __name__ == "__main__":
    unittest.main()
