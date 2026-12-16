"""X65 read-only regression cases. Engine fallback uses synthetic replies."""
import unittest
from unittest.mock import Mock
from tools.elm_console import LiveConsole, decode
from tools.renault_diagnostics import RenaultDiagnostics, positive_response, summary, RenaultResponseError
from tools.virtual_ecu.elm_sim import kwp_frames


class FieldReadTests(unittest.TestCase):
    def setUp(self):
        self.console = Mock()
        self.engine = RenaultDiagnostics(self.console, None)

    def test_srs_records(self):
        raw = "9D F1 2C 57 09 90 12 61 90 0B 41 90 31 55 90 42 48 90 0C 41 90 50 4E 90 50 4E 90 08 61 90 07 21 13"
        reply = positive_response("17FF00", raw, b"\x57", "2C")
        faults = self.engine.decode_faults(None, reply)
        report = summary([dict(module="airbag", address="2C", status="", errors=[], values=[], faults=faults)])
        self.assertIn("Rekordy DTC: 9 • różne kody: 8", report)
        self.assertEqual(report.count("DTC 9050"), 1)
        self.assertIn("4E ×2", report)
        self.assertEqual(len(faults), 9)
        with self.assertRaises(RenaultResponseError):
            self.engine.decode_faults(None, reply[:-1])

    def test_distinct_status_never_merged(self):
        faults = self.engine.decode_faults(None, bytes.fromhex("570290504E905041"))
        report = summary([dict(module="airbag", address="2C", status="", errors=[], values=[], faults=faults)])
        self.assertEqual(report.count("DTC 9050"), 2)

    def test_uch_unsupported_vs_zero(self):
        for addr, raw in [("26", "83 F1 26 7F 17 11 41"), ("01", "82 F1 01 57 00 CB"),
                          ("04", "82 F1 04 57 00 CE")]:
            row = dict(address=addr, errors=[], clip={"matched": True})
            self.console._query.return_value = raw
            self.engine.read_faults(row, None)
            if addr == "26":
                self.assertNotIn("faults", row)
                self.assertIn("NRC 11", row["errors"][0])
            else:
                self.assertEqual(row["faults"], [])

    def test_auto_init_and_wrong_address(self):
        data = "6180" + "00" * 24
        for source in ("7A", "01"):
            self.console._query.side_effect = lambda cmd, *args: {
                "ATFI": "?", "ATSI": "BUS INIT: ERROR",
                "2180": kwp_frames(data, source)}.get(cmd, "OK")
            if source == "7A":
                self.assertEqual(self.engine.connect_ecu("7A"), bytes.fromhex(data))
                self.assertEqual(self.engine.frames[0]["response"], "?")
            else:
                with self.assertRaisesRegex(RenaultResponseError, "innego adresu"):
                    self.engine.connect_ecu("7A")

    def test_fuel_bytes(self):
        console = LiveConsole()
        console.ecu_responds = True
        console.available_parameters = lambda probe: ["0106", "0107"]
        console._query = lambda cmd: {"0106": "41 06 BF", "0107": "41 07 2C"}[cmd]
        text = console.scan_parameters(True)
        self.assertIn("49.2188 % [PID 0106 • A=0xBF]", text)
        self.assertIn("-65.625 % [PID 0107 • A=0x2C]", text)

    def test_empty_vin(self):
        raw = "\r".join(f"49 02 {n:02X} 00 00 00 00" for n in range(1, 6))
        self.assertIn("VIN niedostępny", decode("0902", raw, "5"))
