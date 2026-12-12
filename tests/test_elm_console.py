import unittest
from tools.elm_console import LiveConsole, normalize, decode, CATALOG, adapter_family, st_firmware
from tools.definition_catalog import import_ddt, suggestions, DefinitionLibrary

class FixtureTransport:
    def __init__(self):
        self.calls = []
    def query(self, command):
        self.calls.append(command)
        return "010C\r41 0C 0C 80\r"

class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.console = LiveConsole()

    def test_adapter_family_is_declared_not_authenticated(self):
        self.assertIn("Vgate/vLinker", adapter_family("ELM327 v2.2", "vLinker MC"))
        self.assertIn("ELM", adapter_family("ELM327 v1.5"))
        self.assertIn("Nieustalony", adapter_family("unknown"))

    def test_st_firmware_is_strict(self):
        self.assertEqual(st_firmware("STI", "STI\rSTN2232 v5.10.3\r"), "STN2232 v5.10.3")
        for response in ("?", "OK", "NO DATA", "41 0C 0B A8", "STN2232\rERROR"):
            self.assertIsNone(st_firmware("STI", response))

    def test_sti_explicit_read_and_reset(self):
        class Transport:
            def query(self, command):
                if command != "STI":
                    raise AssertionError(command)
                return "STN2232 v5.10.3"
        self.console.transport = Transport()
        self.assertEqual(self.console.execute("STI")[3], "STN2232 v5.10.3")
        self.assertIn("STN2232", self.console.adapter_description())
        self.console.detach()
        self.assertIsNone(self.console.st_identity)

    def test_normalize(self):
        self.assertEqual(normalize(" 01 0c "), "010C")

    def test_no_transport_no_response(self):
        with self.assertRaises(ValueError):
            self.console.execute("ATI")
        self.assertEqual(len(self.console.history), 0)

    def test_reject_controls_and_chaining(self):
        self.console.transport = FixtureTransport()
        for command in ("ATI\r010C", "ATI\n", "ATI;010C", "ATI\t", "", " "*41,
                        "FFFF", "ATXYZ", "010C010D", " "):
            with self.subTest(command=command), self.assertRaises(ValueError):
                self.console.execute(command)
        self.assertEqual(self.console.transport.calls, [])

    def test_transport_response_not_fabricated(self):
        self.console.transport = FixtureTransport()
        self.assertEqual(self.console.execute("01 0c")[3], "800 rpm")
        self.assertEqual(self.console.transport.calls, ["010C"])

    def test_temperature(self):
        self.assertEqual(decode("0105", "41 05 7B"), "83 °C")

    def test_mismatch_and_length(self):
        self.assertIn("nie pasuje", decode("010C", "41 05 7B"))
        self.assertIn("długość", decode("010C", "41 0C 0C"))

    def test_invalid_hex(self):
        self.assertIn("nierozpoznana", decode("010C", "41 0C GG 80"))

    def test_multiple_frames_not_guessed(self):
        self.assertIn("bez dekodowania", decode("010C", "41 0C 00 00\r41 0C 01 01"))

    def test_no_data(self):
        self.assertEqual(decode("010C", "NO DATA"), "Status adaptera: NO DATA")

    def test_real_clio_kwp_log(self):
        self.assertEqual(decode("010C", "010C\rBUS INIT: OK\r41 0C 0B A8\r"), "746 rpm")
        self.assertEqual(decode("03", "03\r43 00 00 00 00 00 00\r", "5"), "Brak kodów DTC (0)")
        self.assertEqual(decode("07", "07\r7F 07 11\r", "5"), "Usługa nieobsługiwana (NRC 11)")
        self.assertIn("0C", decode("0100", "0100\r41 00 BE 3E B8 11\r"))

    def test_legacy_dtc_codes_and_invalid_frames(self):
        self.assertEqual(decode("03", "43 01 33 C1 23 00 00", "A5"),
                         "Kody DTC (2): P0133, U0123")
        self.assertIn("niepotwierdzony", decode("03", "43 00 00", "6"))
        self.assertIn("Nieprawidłowa", decode("03", "43 01", "5"))
        self.assertIn("bez dekodowania", decode("03", "43 00 00\r43 01 33", "5"))

    def test_one_click_scan(self):
        replies = {"0100": "0100\r41 00 BE 3E B8 11\r", "ATDPN": "ATDPN\r5\r",
                   "03": "03\r43 00 00 00 00 00 00\r", "07": "07\r7F 07 11\r"}
        calls = []
        class Transport:
            def query(self, command):
                calls.append(command)
                return replies[command]
        self.console.transport = Transport()
        result = self.console.scan_faults()
        self.assertEqual(calls, ["0100", "ATDPN", "03", "07"])
        self.assertIn("Zapisane: Brak kodów DTC (0)", result)
        self.assertIn("Oczekujące: Usługa nieobsługiwana", result)
        self.assertTrue(self.console.ecu_responds)

    def test_scan_without_ecu(self):
        calls = []
        class Transport:
            def query(self, command):
                calls.append(command)
                return "NO DATA"
        self.console.transport = Transport()
        self.assertIn("Brak potwierdzenia", self.console.scan_faults())
        self.assertEqual(calls, ["0100"])
        self.assertFalse(self.console.ecu_responds)

    def test_legacy_vehicle_identity(self):
        vin = b"ABC12345678901234"
        payload = b"\x00" * 3 + vin
        frames = ["49 02 %02X " % (i + 1) + payload[i*4:i*4+4].hex(" ")
                  for i in range(5)]
        raw = "\r".join(["0902"] + frames)
        self.assertEqual(decode("0902", raw, "5"), "VIN: " + vin.decode())
        self.assertIn("niejednoznaczna", decode("0902", "\r".join(frames[:-1]), "5"))
        self.assertIn("niejednoznaczna", decode("0902", "\r".join(frames[::-1]), "5"))
        self.assertIn("Niepotwierdzony", decode("0902", raw, "6"))
        self.assertIn("Usługa nieobsługiwana", decode("0900", "7F 09 11", "5"))

    def test_calibration(self):
        payload = b"CALIBRATION12345"
        raw = "\r".join("49 04 %02X " % (i + 1) + payload[i*4:i*4+4].hex(" ")
                        for i in range(4))
        self.assertEqual(decode("0904", raw, "5"), "CALID: CALIBRATION12345")

    def test_generic_fault_labels(self):
        result = self.console.fault_details("Kody DTC (2): P0301, U0123")
        self.assertIn("cylinder 1", result)
        self.assertIn("U0123 — Brak zweryfikowanego opisu", result)

    def test_supported_parameter_snapshot(self):
        calls = []
        replies = {"0100": "41 00 00 30 00 00", "010B": "41 0B 28", "010C": "41 0C 0B A8"}
        class Transport:
            def query(self, command):
                calls.append(command)
                return replies[command]
        self.console.transport = Transport()
        result = self.console.scan_parameters()
        self.assertEqual(calls, ["0100", "010B", "010C"])
        self.assertIn("40 kPa", result)
        self.assertIn("746 rpm", result)

    def test_identity_gates_queries_by_support(self):
        calls = []
        replies = {"0100": "41 00 BE 3E B8 11", "ATDPN": "5", "0900": "7F 09 11"}
        class Transport:
            def query(self, command):
                calls.append(command)
                return replies[command]
        self.console.transport = Transport()
        result = self.console.scan_identity()
        self.assertEqual(calls, ["0100", "ATDPN", "0900"])
        self.assertIn("nieustalone", result)
        self.assertIn("Usługa nieobsługiwana", result)

    def test_suggestions(self):
        self.assertEqual(self.console.suggestions("obroty")[0][0], "010C")
        self.assertEqual(self.console.suggestions("01 0C")[0][0], "010C")

    def test_favorites(self):
        self.console.toggle_favorite("010C")
        self.assertEqual(self.console.suggestions()[0][0], "010C")

    def test_bounded_history(self):
        self.console.transport = FixtureTransport()
        for _ in range(110):
            self.console.execute("010C")
        self.assertEqual(len(self.console.history), 100)

    def test_ddt_import_metadata(self):
        raw = b'<ECU xmlns="urn:ddt"><Requests><Request Name="Engine speed"/></Requests></ECU>'
        index = import_ddt(raw)
        self.assertEqual(suggestions(index, "speed"), ["Engine speed"])
        self.assertEqual(len(index["sha256"]), 64)

    def test_ddt_reject_invalid(self):
        for raw in (b"<CLIP/>", b"<!DOCTYPE x><x/>", b"<ECU>", b"<ECU><Requests/></ECU>"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                import_ddt(raw)

class DefinitionLibraryTests(unittest.TestCase):
    def setUp(self):
        self.lib = DefinitionLibrary()
        self.a = b'<ECU><Requests><Request Name="Engine speed"/></Requests></ECU>'
        self.b = b'<ECU><Requests><Request Name="Wheel speed"/></Requests></ECU>'

    def test_multiple_profiles(self):
        self.assertTrue(self.lib.add(self.a))
        self.assertTrue(self.lib.add(self.b))
        self.assertEqual(self.lib.count, 2)
        matches = self.lib.search("speed")
        self.assertEqual({name for name, _ in matches}, {"Engine speed", "Wheel speed"})
        self.assertEqual(len({digest for _, digest in matches}), 2)

    def test_deduplicate(self):
        self.assertTrue(self.lib.add(self.a))
        self.assertFalse(self.lib.add(self.a))
        self.assertEqual(self.lib.count, 1)

    def test_profile_limit(self):
        self.lib.max_profiles = 1
        self.lib.add(self.a)
        with self.assertRaises(ValueError):
            self.lib.add(self.b)
        self.assertEqual(self.lib.count, 1)

    def test_name_limit(self):
        self.lib.max_names = 1
        self.lib.add(self.a)
        with self.assertRaises(ValueError):
            self.lib.add(self.b)
        self.assertEqual(self.lib.count, 1)

    def test_filter_and_limit(self):
        self.lib.add(self.a)
        self.lib.add(self.b)
        self.assertEqual(len(self.lib.search("speed", limit=1)), 1)
        self.assertEqual(self.lib.search("unknown"), [])

if __name__ == "__main__":
    unittest.main()
