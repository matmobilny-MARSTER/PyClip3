import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from tools.definition_index import DefinitionIndex
from tools.elm_console import LiveConsole, decode
from tools.renault_diagnostics import RenaultDiagnostics, RenaultResponseError, positive_response, uch_feature_rows
from tools.virtual_ecu.elm_sim import ElmSession, kwp_frames
from tools.virtual_ecu.replay import Replay

# Synthetic transport fixture. It models the STD_A layout and a two-byte UCH
# payload so that protocol handling can be tested independently of OEM files.
ECULIST = """<Index><Function Address="38"><Target href="UCH___X65_Phase_2_Soft4.1a5.2.xml">
<Projects><X65/></Projects><AutoIdent DiagVersion="4" Supplier="C9F" Soft="0004" Version="0007"/>
</Target></Function></Index>"""
DDT = """<ECU><AutoIdent DiagVersion="4" Supplier="C9F" Soft="0004" Version="0007"/>
<Datas><Data Name="CAR Client activé"><Bits count="1"><List>
<Item Value="0" Text="non"/><Item Value="1" Text="oui"/></List></Bits></Data>
<Data Name="Autorisation condamnation en roulant"><Bits count="1"><List>
<Item Value="0" Text="non"/><Item Value="1" Text="oui"/></List></Bits></Data></Datas>
<Requests Endian="Big"><Request Name="Read configuration"><Sent><SentBytes>21D0</SentBytes></Sent>
<Received MinBytes="4"><DataItem Name="CAR Client activé" FirstByte="3"/>
<DataItem Name="Autorisation condamnation en roulant" FirstByte="3"/></Received></Request>
<Request Name="Write configuration"><Sent><SentBytes>3BD0FF</SentBytes></Sent>
<Received/></Request></Requests></ECU>"""
IDENTIFICATION = "61 80 82 00 23 40 45 04 43 39 46 00 00 00 00 00 00 04 00 07 00 00 00 00 00 00"


class ScriptedAdapter:
    def __init__(self, changes=None):
        self.commands = []
        self.address = None
        self.headers = False
        self.responses = {"ATZ": "ELM327 v1.5", "ATI": "ELM327 v1.5",
                          "STI": "?", "0100": "41 00 BE 3E B8 11", "ATDPN": "5", "ATFI": "BUS INIT: OK",
                          "81": "C1", "10C0": "50 C0", "2180": IDENTIFICATION, "21D0": "61 D0 80 00"}
        self.responses.update(changes or {})

    def query(self, command):
        self.commands.append(command)
        if command.startswith("ATSH"):
            self.address = command[6:8]
        if command in ("ATH0", "ATH1"):
            self.headers = command == "ATH1"
        if command in self.responses:
            response = self.responses[command]
            if self.headers and command in ("81", "10A0", "10C0", "2180", "21D0"):
                return kwp_frames(response, self.address)
            return response
        if command.startswith("AT"):
            return "OK"
        raise AssertionError(f"Unexpected vehicle request {command}")


class RenaultTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.archive = self.root / "ddt.zip"
        with ZipFile(self.archive, "w") as archive:
            archive.writestr("database/ecus/eculist.xml", ECULIST)
            archive.writestr("database/ecus/UCH___X65_Phase_2_Soft4.1a5.2.xml", DDT)
        self.index = DefinitionIndex(self.root / "ddt.sqlite")
        self.index.install_ddt_zip(self.archive)

    def run_uch(self, changes=None):
        adapter = ScriptedAdapter(changes)
        console = LiveConsole()
        console.attach(adapter)
        progress = []
        engine = RenaultDiagnostics(console, self.index)
        row, = engine.scan("uch", progress.append)
        self.assertEqual(adapter.commands[-2:], ["0100", "ATDPN"])
        self.assertTrue(console.ecu_responds)
        self.assertEqual(progress, ["1/1 • UCH"])
        self.assertNotIn("3BD0FF", adapter.commands)
        self.assertNotIn("10C0", adapter.commands)
        self.assertEqual(engine.frames[0]["address"], "26")
        return row

    def test_addressed_exact_identity_and_uch_config(self):
        self.assertEqual(self.index.coverage(), (2, 1, 1))
        data = self.run_uch()
        self.assertEqual(data["clip"]["profile_id"], "5002")
        self.assertEqual(self.index.candidates(data["identity"], "01"), [])
        self.assertEqual(uch_feature_rows(data["values"])[0]["state"], "Aktywna")
        self.assertEqual(uch_feature_rows(self.run_uch({"21D0": "61 D0 00 00"})["values"])[0]["state"],
                         "Nieaktywna")
        self.assertEqual(uch_feature_rows(data["values"])[1]["state"], "Niezweryfikowana")
        self.assertEqual(data["values"][0]["options"], {"0": "non", "1": "oui"})
        self.assertEqual(self.index.read_plans(data["profile"], "condamnation"),
                         [("21D0", "Read configuration")])

    def test_selected_read_is_blocked_when_fresh_profile_does_not_match(self):
        adapter = ScriptedAdapter()
        console = LiveConsole()
        console.attach(adapter)
        engine = RenaultDiagnostics(console, self.index)
        row, = engine.scan("parameter", target="uch", command="21D0",
                           expected_profile="previous-definition-hash")
        self.assertIn("zmieniła się identyfikacja", row["status"])
        self.assertNotIn("21D0", adapter.commands)

    def test_unknown_identity_never_sends_config_reads(self):
        row = self.run_uch({"2180": IDENTIFICATION.replace("00 04 00 07", "00 04 00 08"),
                            "21D0": None})
        self.assertNotIn("plans", row)
        self.assertEqual(row["values"], [])

    def test_power_steering_uses_its_own_diagnostic_session(self):
        adapter = ScriptedAdapter({"10A0": "50 A0"})
        console = LiveConsole()
        console.attach(adapter)
        engine = RenaultDiagnostics(console, self.index)
        engine.scan("identity", target="eps")
        self.assertIn("10A0", adapter.commands)
        self.assertNotIn("10C0", adapter.commands)

    def test_slow_initialization_on_fast_failure(self):
        row = self.run_uch({"ATFI": "BUS INIT: ERROR"})
        self.assertEqual(row["clip"]["profile_id"], "5002")
        self.assertEqual(uch_feature_rows(row["values"])[0]["state"], "Aktywna")

    def test_timeout_and_unsupported_configuration(self):
        for response, state in (("NO DATA", "Błąd odczytu"), ("7F 21 31", "Nieobsługiwana"),
                                ("61 D0 80", "Błąd odczytu")):
            with self.subTest(response=response):
                row = self.run_uch({"21D0": response})
                self.assertEqual(uch_feature_rows(row["values"], row["uch_error"])[0]["state"], state)

    def test_vlinker_restores_full_timeout_and_retries_only_the_read(self):
        adapter = ScriptedAdapter({"STI": "vLinker MC v2.2.92", "STDI": "vLinker MC r1.0"})
        console = LiveConsole()
        console.attach(adapter, transport_kind="Bluetooth")
        engine = RenaultDiagnostics(console, self.index)
        for _ in range(3):
            engine.scan("uch")
        self.assertNotIn("ATSTC8", adapter.commands)
        original_query = adapter.query
        missed = False

        def delayed(command):
            nonlocal missed
            if command == "21D0" and not missed:
                missed = True
                adapter.commands.append(command)
                return "NO DATA"
            return original_query(command)

        adapter.query = delayed
        start = len(adapter.commands)
        row, = engine.scan("uch")
        commands = adapter.commands[start:]
        first_read = commands.index("21D0")
        self.assertEqual(commands[first_read - 1:first_read + 3], ["ATSTC8", "21D0", "ATSTFA", "21D0"])
        self.assertEqual(uch_feature_rows(row["values"])[0]["state"], "Aktywna")

    def test_negative_pending_and_unexpected_frames(self):
        self.assertEqual(positive_response("2180", "7F 21 78\r61 80 03", b"\x61\x80"),
                         b"\x61\x80\x03")
        for frame in ("7F 21 78", "BUS ERROR", "61 80 03\r61 80 04", "61 01 000"):
            with self.assertRaises(RenaultResponseError):
                positive_response("2180", frame, b"\x61\x80")

    def test_long_frames_and_pending_use_the_same_verified_address(self):
        diagnostic = b"\x61\x80" + bytes(range(100))
        positive = kwp_frames(diagnostic.hex().upper(), "26")
        pending = kwp_frames("7F 21 78", "26")
        self.assertEqual(positive_response("2180", pending + "\r" + positive, b"\x61\x80", "26"),
                         diagnostic)
        for response in (positive[:-2], positive[:-2] + "00",
                         kwp_frames(diagnostic.hex().upper(), "01"), diagnostic.hex()):
            with self.subTest(response=response):
                with self.assertRaises(RenaultResponseError):
                    positive_response("2180", response, b"\x61\x80", "26")

    def test_elm_simulator_addressing_and_recorded_obd_sample(self):
        class Transport:
            def __init__(self):
                # The OBD sample is a captured Clio II response. The UCH fixture is synthetic.
                trace = Replay({"version": 1, "samples": [
                    {"command": "0100", "response": "41 00 BE 3E B8 11"},
                    {"command": "0100", "response": "41 00 BE 3E B8 11"},
                    {"command": "010C", "response": "41 0C 0B A8"},
                ]})
                self.elm = ElmSession(replay=trace, kwp={"26": {"2180": IDENTIFICATION,
                                                                "21D0": "61 D0 80 00"}})

            def query(self, command):
                return self.elm.reply(command).decode("ascii").removesuffix(">")

        console = LiveConsole()
        console.attach(Transport())
        self.assertEqual(console.sample("010C"), 746)
        engine = RenaultDiagnostics(console, self.index)
        rows = engine.scan()
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[2]["clip"]["profile_id"], "5002")
        self.assertTrue(all(not row.get("clip") for row in rows if row["module"] != "uch"))
        self.assertTrue(console.ecu_responds)

    def test_std_a_faults_require_complete_record_count(self):
        engine = RenaultDiagnostics(LiveConsole(), self.index)
        self.assertEqual(engine.decode_faults(None, bytes.fromhex("57011234A0")),
                         [{"hex": "1234", "status": "A0", "labels": []}])
        self.assertEqual(engine.decode_faults(None, bytes.fromhex("5700")), [])
        with self.assertRaises(RenaultResponseError):
            engine.decode_faults(None, bytes.fromhex("57021234A0"))

    def test_install_bootstrap_is_idempotent(self):
        asset = self.root / "x65.sqlite.gz"
        asset.write_bytes(gzip.compress(self.index.path.read_bytes()))
        target = DefinitionIndex(self.root / "installed.sqlite")
        target.initialize(asset)
        self.assertEqual(target.counts(), self.index.counts())
        asset.write_bytes(b"bad")
        target.initialize(asset)
        self.assertEqual(target.counts(), self.index.counts())

    def test_iso_mode_09_legacy_count_and_malformed_reply(self):
        self.assertEqual(decode("0900", "49 00 01 40 00 00 00", "5"), "Obsługiwane informacje: 02")
        self.assertIn("nie zwrócił kompletnej maski", decode("0900", "49 00 01 40 00", "5"))
        self.assertIn("identyfikacji Renault", decode("0900", "41 FF 00", "5"))


if __name__ == "__main__":
    unittest.main()
