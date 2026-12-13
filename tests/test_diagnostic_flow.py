import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.definition_catalog import DefinitionLibrary
from tools.diagnostic_sessions import LiveMeasurements, diagnostic_report, export_report, recent_reports, save_report
from tools.elm_console import INITIALIZE, LiveConsole


class ReplayTransport:
    def __init__(self, replies):
        self.replies = replies
        self.calls = []

    def query(self, command):
        self.calls.append(command)
        reply = self.replies[command]
        if isinstance(reply, Exception):
            raise reply
        return reply


class DiagnosticFlowTests(unittest.TestCase):
    def setUp(self):
        self.console = LiveConsole()
        self.replies = {
            "ATZ": "ATZ\r\rELM327 v1.5\r",
            **dict.fromkeys(INITIALIZE[1:], "OK\r"),
            "ATI": "ELM327 v1.5\r",
            "STI": "?",
            "ATRV": "ATRV\r14.0V\r14.0V\r",
            "ATDPN": "ATDPN\r5\r",
            "0100": "0100\r41 00 BE 3E B8 11\r",
            "010C": "010C\rBUS INIT: OK\r41 0C 0B A8\r",
            "03": "03\r43 00 00 00 00 00 00\r",
            "07": "07\r7F 07 11\r",
            "0120": "41 20 80 00 00 00",
        }
        self.transport = ReplayTransport(self.replies)

    def test_initialization_and_captured_clio_values(self):
        self.assertEqual(self.console.attach(self.transport), "ELM327 v1.5")
        self.assertEqual(self.transport.calls, [*INITIALIZE, "ATI", "STI", "0100", "ATDPN"])
        self.assertEqual(self.console.protocol_label(), "ISO 14230-4 KWP2000 (Fast Init)")
        self.assertEqual(self.console.sample("ATRV"), 14.0)
        self.replies["ATRV"] = "ATRV\r14.1V\r14.1V\r"
        self.assertEqual(self.console.sample("ATRV"), 14.1)
        self.assertEqual(self.console.sample("010C"), 746)
        commands = self.console.available_parameters()
        self.assertEqual(commands[-1], "0121")
        self.assertNotIn("0120", commands)
        result = self.console.scan_faults()
        self.assertIn("Zapisane: Brak kodów DTC", result)
        self.assertIn("Oczekujące: Usługa nieobsługiwana", result)
        self.assertIn("Obecne: status Renault wymaga", result)
        self.assertNotIn("04", self.transport.calls)

    def test_adapter_profiles_require_reported_command_capabilities(self):
        self.replies.update(STI="vLinker MC v2.2.92", STDI="vLinker MC r1.0")
        self.console.attach(self.transport, "Paired vLinker MC", "Bluetooth")
        self.assertEqual(self.console.profile.name, "vLinker MC Bluetooth Classic")
        self.assertEqual(set(self.console.evidence), {"STI", "STDI"})
        self.console.restore_obd()
        self.assertEqual(set(self.console.evidence), {"STI", "STDI"})
        self.console.detach()
        self.assertEqual(self.console.evidence, {})
        self.console.attach(self.transport, "", "USB")
        self.assertEqual(self.console.profile.name, "ELM327")
        self.replies["STI"] = "?"
        self.console.attach(self.transport, "Paired vLinker MC", "Bluetooth")
        self.assertEqual(self.console.profile.name, "ELM327")
        self.assertEqual(self.console.execute("STI")[3], "Polecenie nieobsługiwane")

    def test_adapter_without_communication_and_disconnect_recovery(self):
        self.replies["0100"] = "UNABLE TO CONNECT"
        self.console.attach(self.transport)
        self.assertFalse(self.console.ecu_responds)
        self.assertIsNone(self.console.protocol)
        self.assertNotIn("ATDPN", self.transport.calls)
        self.assertIn("Brak potwierdzenia", self.console.scan_all())

        self.replies["0100"] = OSError("timeout")
        with self.assertRaises(OSError):
            self.console.attach(self.transport)
        self.assertIsNone(self.console.transport)
        self.assertIsNone(self.console.protocol)

    def test_invalid_initialization_stops_without_a_vehicle_command(self):
        self.replies["ATH0"] = "?"
        with self.assertRaisesRegex(ValueError, "ATH0"):
            self.console.attach(self.transport)
        self.assertNotIn("0100", self.transport.calls)

    def test_unqualified_requests_and_multiline_value(self):
        self.console.attach(self.transport)
        for command in ("04", "2180", "1081", "3B01", "ATSH8110F1", "010C\r04"):
            with self.assertRaises(ValueError):
                self.console.execute(command)
        self.replies["010C"] = "41 0C 0B A8\r41 0C 0B A9"
        self.assertIsNone(self.console.sample("010C"))

    def test_live_session_exports_and_reload(self):
        measured = LiveMeasurements()
        for i, value in enumerate((746, 800, 900)):
            measured.add("010C", value, measured.started + i)
        report = diagnostic_report("Parametry na żywo", "Silnik", "5", measured)
        self.assertEqual(report["statistics"]["010C"]["minimum"], 746)
        self.assertEqual(report["statistics"]["010C"]["maximum"], 900)
        self.assertAlmostEqual(report["statistics"]["010C"]["mean"], 2446 / 3)
        self.assertIn("010C,Obroty silnika,746,rpm", export_report(report, "csv"))
        self.assertIn("średnia", export_report(report, "txt"))
        self.assertEqual(len(json.loads(export_report(report, "json"))["samples"]), 3)
        with TemporaryDirectory() as directory:
            self.assertTrue(save_report(directory, report).is_file())
            self.assertEqual(list(recent_reports(directory))[0]["protocol"], "5")

    def test_complete_log_retains_addressed_frames_and_link_failures(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "trace.txt"
            console = LiveConsole(path)
            console.attach(self.transport)
            for attempt in range(120):
                self.replies["ATRV"] = f"{attempt / 10:.1f}V"
                console.execute("ATRV")
            self.replies["2180"] = OSError("timeout")
            with self.assertRaises(OSError):
                console._query("2180", "7A")
            content = path.read_text(encoding="utf-8")
            self.assertEqual(content.count("> ATRV\n"), 120)
            self.assertIn("KWP 7A\n> 2180\n! timeout", content)
            self.assertEqual(console.link_errors, 1)

    def test_renault_numeric_samples_keep_definition_units_in_csv(self):
        signal = "Temperatura sterownika"
        measured = LiveMeasurements({signal: ("2187", signal, "°C")})
        measured.add(signal, 37, measured.started)
        report = diagnostic_report("Pomiary Renault", "", "5", measured)
        self.assertIn(f"0.0,2187,{signal},37,°C", export_report(report, "csv"))
        self.assertIn("37 °C", export_report(report, "txt"))

    def test_freeze_frame_reads_only_supported_pids_of_the_selected_frame(self):
        self.replies.update({"03": "43 01 33", "020000": "42 00 00 40 10 00 00",
                             "020200": "42 02 00 01 33", "020C00": "42 0C 00 0B A8"})
        self.console.attach(self.transport)
        report = self.console.scan_faults()
        self.assertIn("P0133", report)
        self.assertIn("746 rpm", report)
        self.replies["020200"] = "42 02 01 01 33"
        self.assertIn("Brak potwierdzonej migawki", self.console.scan_faults())

    def test_definition_survives_restart(self):
        with TemporaryDirectory() as directory:
            raw = b'<ECU><Requests><Request Name="Water temperature"/></Requests></ECU>'
            self.assertTrue(DefinitionLibrary(directory).import_file(raw))
            recovered = DefinitionLibrary(directory)
            self.assertEqual(recovered.search("water")[0][0], "Water temperature")
            self.assertFalse(recovered.import_file(raw))
            Path(directory, "definitions", "0" * 64 + ".json").write_text("{")
            self.assertEqual(DefinitionLibrary(directory).count, 1)


if __name__ == "__main__":
    unittest.main()
