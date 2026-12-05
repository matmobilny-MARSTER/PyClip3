import json
import tempfile
import threading
import unittest
from pathlib import Path
from elm_sim import ElmSession, Server
from lab_client import LabClient
from replay import Replay, MAX_BYTES

def fixture():
    return {"version": 1, "samples": [
        {"command": "010C", "response": "41 0C 0C 80"},
        {"command": "010D", "response": "41 0D 00"},
        {"command": "010C", "response": "41 0C 25 80"},
        {"command": "010C", "response": "BUS ERROR"},
    ]}

class ReplayTests(unittest.TestCase):
    def test_per_pid_order_and_exhaustion(self):
        cursor = Replay(fixture()).cursor()
        self.assertEqual(cursor.next("010D"), "41 0D 00")
        self.assertEqual(cursor.next("010C"), "41 0C 0C 80")
        self.assertEqual(cursor.next("010C"), "41 0C 25 80")
        self.assertEqual(cursor.next("010C"), "BUS ERROR")
        self.assertEqual(cursor.next("010C"), "NO DATA")
        self.assertEqual(cursor.next("03"), "NO DATA")

    def test_session_isolation_and_format(self):
        replay = Replay(fixture())
        a, b = ElmSession(replay=replay), ElmSession(replay=replay)
        a.reply("ATE0")
        a.reply("ATS0")
        self.assertEqual(a.reply("010C"), b"410C0C80\r>")
        self.assertEqual(a.reply(""), b"410C2580\r>")
        self.assertEqual(b.reply("010C"), b"010C\r41 0C 0C 80\r>")
        self.assertEqual(a.reply("04"), b"?\r>")

    def test_invalid_fixtures(self):
        for command, response in [
            ("04", "44"), ("0902", "49 02 01"), ("010C", "41 0D 00"),
            ("010C", "41 0C"), ("010C", "41 0C 00 00\r>"),
            ("010C", "PRIVATE TEXT"), ("010C", "41 0c 00 00"),
            ([], "NO DATA"), ("03", "43 00"),
        ]:
            with self.subTest(command=command, response=response), self.assertRaises(ValueError):
                Replay({"version": 1, "samples": [{"command": command, "response": response}]})
        doc = fixture()
        doc["samples"][0]["vin"] = "placeholder"
        with self.assertRaises(ValueError):
            Replay(doc)
        for doc in [{}, {"version": True, "samples": fixture()["samples"]},
                    {"version": 1, "samples": []}, dict(fixture(), metadata="private")]:
            with self.assertRaises(ValueError):
                Replay(doc)

    def test_file_bounds_and_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "fixture.json"
            p.write_text(json.dumps(fixture()), encoding="utf-8")
            self.assertEqual(Replay.load(p).cursor().next("010C"), "41 0C 0C 80")
            p.write_text('{"version":1,"version":1,"samples":[]}', encoding="utf-8")
            with self.assertRaises(ValueError):
                Replay.load(p)
            p.write_bytes(b" " * (MAX_BYTES + 1))
            with self.assertRaises(ValueError):
                Replay.load(p)

    def test_tcp_replay_reconnect(self):
        with Server(replay=Replay(fixture())) as server:
            thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
            thread.start()
            a, b = [LabClient(server.server_address[1], timeout=2) for _ in range(2)]
            try:
                a.connect()
                b.connect()
                for client in (a, b):
                    self.assertEqual(client.read("010C"), bytes.fromhex("410C0C80"))
                    self.assertEqual(client.read("010C"), bytes.fromhex("410C2580"))
                    self.assertEqual(client.read("010C"), "BUS ERROR")
                    self.assertEqual(client.read("010C"), "NO DATA")
                a.connect()
                self.assertEqual(a.read("010C"), bytes.fromhex("410C0C80"))
            finally:
                a.close()
                b.close()
                server.shutdown()
                thread.join(2)
