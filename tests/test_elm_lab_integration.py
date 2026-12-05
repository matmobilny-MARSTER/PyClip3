"""Cross-layer checks using the existing synthetic lab only; never vehicle I/O."""
import unittest
from tools.elm_capture import classify_capture
from tools.elm_view import describe_capture
from tools.virtual_ecu.elm_sim import ElmSession


class ElmLabIntegrationTests(unittest.TestCase):
    def capture(self, scenario, request, compact=False):
        session = ElmSession(scenario)
        session.reply("ATE0")
        if compact:
            session.reply("ATS0")
        return session.reply(request).decode("ascii")

    def test_synthetic_measurement_frames(self):
        for scenario in ("idle", "driving", "fault"):
            for compact in (False, True):
                for request in ("0105", "010C", "010D"):
                    with self.subTest(scenario=scenario, compact=compact, request=request):
                        response = self.capture(scenario, request, compact)
                        parsed = classify_capture(response)
                        self.assertEqual(parsed["status"], "unverified_hex")
                        self.assertEqual(len(parsed["frames"]), 1)
                        self.assertTrue(parsed["frames"][0].startswith("41"+request[2:]))
                        self.assertIn("nie potwierdzają", describe_capture(response))

    def test_fault_inventory_is_not_interpreted_as_real(self):
        response = self.capture("fault", "03")
        self.assertEqual(classify_capture(response)["status"], "unverified_hex")
        self.assertIn("offline", describe_capture(response))

    def test_missing_and_bus_error(self):
        for scenario, expected in (("no-data", "no_data"), ("bus-error", "bus_error")):
            with self.subTest(scenario=scenario):
                self.assertEqual(classify_capture(self.capture(scenario, "010C")),
                                 {"status": expected, "frames": []})

    def test_truncated_and_combined_captures(self):
        response = self.capture("idle", "010C")
        for invalid in (response[:-1], response+response):
            self.assertEqual(classify_capture(invalid),
                             {"status": "incomplete_or_multiple", "frames": []})

    def test_unsupported(self):
        self.assertEqual(classify_capture(self.capture("idle", "INVALID"))["status"], "unsupported")

    def test_ambiguous_mixed_reply(self):
        response = self.capture("idle", "010C")
        self.assertEqual(classify_capture(response[:-1]+"NO DATA\r>"),
                         {"status": "ambiguous", "frames": []})

    def test_oversize(self):
        with self.assertRaises(ValueError):
            classify_capture("A"*8193+">")
