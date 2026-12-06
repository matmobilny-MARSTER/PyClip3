import unittest
from tools.elm_console import OfflineConsole, normalize, decode, CATALOG

class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.console = OfflineConsole()

    def test_normalize(self):
        self.assertEqual(normalize(" 01 0c "), "010C")

    def test_reject_controls_and_chaining(self):
        for command in ("ATI\r010C", "ATI\n", "ATI;010C", "ATI\t", "", " "*41):
            with self.subTest(command=command), self.assertRaises(ValueError):
                self.console.execute(command)
        self.assertEqual(len(self.console.history), 0)

    def test_reject_unknown(self):
        for command in ("FFFF", "ATXYZ", "010C010D", " "):
            with self.subTest(command=command), self.assertRaises(ValueError):
                self.console.execute(command)
        self.assertEqual(len(self.console.history), 0)

    def test_rpm(self):
        self.assertEqual(self.console.execute("01 0c")[3], "800 rpm")

    def test_temperature(self):
        self.assertEqual(self.console.execute("0105")[3], "83 °C")

    def test_speed(self):
        self.assertEqual(self.console.execute("010D")[3], "0 km/h")

    def test_mismatch_and_length(self):
        self.assertIn("nie pasuje", decode("010C", "41 05 7B"))
        self.assertIn("długość", decode("010C", "41 0C 0C"))

    def test_invalid_hex(self):
        self.assertIn("nierozpoznana", decode("010C", "41 0C GG 80"))

    def test_suggestions(self):
        self.assertEqual(self.console.suggestions("obroty")[0][0], "010C")
        self.assertEqual(self.console.suggestions("01 0C")[0][0], "010C")

    def test_favorites(self):
        self.console.toggle_favorite("010C")
        self.assertEqual(self.console.suggestions()[0][0], "010C")
        self.console.toggle_favorite("010C")
        self.assertNotIn("010C", self.console.favorites)

    def test_bounded_history(self):
        for _ in range(110):
            self.console.execute("ATI")
        self.assertEqual(len(self.console.history), 100)

    def test_export_label(self):
        self.console.execute("ATRV")
        self.assertIn("SYMULACJA OFFLINE", self.console.export())
        self.assertIn("12.6V", self.console.export())

    def test_catalogue(self):
        for command, _, _, _ in CATALOG:
            with self.subTest(command=command):
                self.assertEqual(self.console.execute(command)[0], command)

if __name__ == "__main__":
    unittest.main()
