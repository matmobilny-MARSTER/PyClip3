import unittest
from tools.elm_console import LiveConsole, normalize, decode, CATALOG
from tools.definition_catalog import import_ddt, suggestions

class FixtureTransport:
    def __init__(self):
        self.calls = []
    def query(self, command):
        self.calls.append(command)
        return "010C\r41 0C 0C 80\r"

class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.console = LiveConsole()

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

if __name__ == "__main__":
    unittest.main()
