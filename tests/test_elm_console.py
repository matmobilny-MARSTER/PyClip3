import unittest
from tools.elm_console import LiveConsole, normalize, decode, CATALOG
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
