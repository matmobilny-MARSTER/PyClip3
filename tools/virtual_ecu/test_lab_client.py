from contextlib import contextmanager
import threading
import unittest
from elm_sim import Server
from lab_client import LabClient, LabDisconnected, LabTimeout, LabProtocolError

@contextmanager
def running(**kwargs):
    with Server(**kwargs) as srv:
        thread = threading.Thread(target=lambda: srv.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        client = LabClient(srv.server_address[1], timeout=0.5)
        try:
            client.connect()
            yield srv, client
        finally:
            client.close()
            srv.shutdown()
            thread.join(2)

class ClientTests(unittest.TestCase):
    def test_fragmented_payload(self):
        with running(wire_fault="fragment") as (_, client):
            self.assertEqual(client.read("010C"), bytes.fromhex("410C0C80"))
            self.assertEqual(client.read("010D"), bytes.fromhex("410D00"))

    def test_short_delay(self):
        with running(wire_fault="delay", delay_seconds=0.01) as (_, client):
            self.assertEqual(client.read("0105"), bytes.fromhex("41057D"))

    def test_deadline_and_reconnect(self):
        with running(wire_fault="delay", delay_seconds=0.25) as (srv, client):
            client.timeout = 0.05
            with self.assertRaises(LabTimeout):
                client.read("010C")
            self.assertIsNone(client.sock)
            srv.wire_fault = "none"
            client.timeout = 0.5
            client.connect()
            self.assertEqual(client.read("010C"), bytes.fromhex("410C0C80"))

    def test_disconnected_or_truncated(self):
        for fault in ("disconnect", "truncate"):
            with self.subTest(fault=fault), running(wire_fault=fault) as (srv, client):
                with self.assertRaises(LabDisconnected):
                    client.read("010C")
                self.assertIsNone(client.sock)
                srv.wire_fault = "none"
                client.connect()
                self.assertEqual(client.read("010D"), bytes.fromhex("410D00"))

    def test_invalid_or_oversize_payload(self):
        for fault in ("malformed", "oversize"):
            with self.subTest(fault=fault), running(wire_fault=fault) as (_, client):
                with self.assertRaises(LabProtocolError):
                    client.read("010C")
                self.assertIsNone(client.sock)

    def test_status_not_parsed_as_measurement(self):
        for scenario, expected in (("no-data", "NO DATA"), ("bus-error", "BUS ERROR")):
            with self.subTest(scenario=scenario), running(scenario=scenario) as (_, client):
                self.assertEqual(client.read("010C"), expected)

    def test_allowlist(self):
        with running() as (_, client):
            for cmd in ("04", "2E0000", "3101", "2701", "0101", "ATZ"):
                with self.subTest(cmd=cmd), self.assertRaises(ValueError):
                    client.read(cmd)
            self.assertEqual(client.read("010C"), bytes.fromhex("410C0C80"))

    def test_repeated_reads(self):
        with running(scenario="driving") as (_, client):
            for _ in range(100):
                self.assertEqual(client.read("010C"), bytes.fromhex("410C2580"))
                self.assertEqual(client.read("010D"), bytes.fromhex("410D32"))
