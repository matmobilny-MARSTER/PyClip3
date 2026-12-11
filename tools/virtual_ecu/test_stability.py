"""Deterministic short stress tests against synthetic loopback ECU only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import threading
import unittest

from elm_sim import Server
from lab_client import LabClient, LabDisconnected

@contextmanager
def serve(**kwargs):
    with Server(**kwargs) as server:
        thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(3)

def check_read(client, cmd, expected):
    value = client.read(cmd)
    if value != expected:
        raise AssertionError(f"{cmd}: {value!r} != {expected!r}")

class StabilityTests(unittest.TestCase):
    def test_eight_parallel_clients(self):
        with serve(scenario="driving") as server:
            barrier = threading.Barrier(8, timeout=10)
            def worker(index):
                client = LabClient(server.server_address[1], timeout=3)
                try:
                    client.connect()
                    barrier.wait()
                    for _ in range(100):
                        check_read(client, "010C", bytes.fromhex("410C2580"))
                        check_read(client, "010D", bytes.fromhex("410D32"))
                        check_read(client, "0105", bytes.fromhex("410582"))
                        check_read(client, "03", bytes.fromhex("430000"))
                    return 400
                finally:
                    client.close()
            with ThreadPoolExecutor(max_workers=8) as pool:
                self.assertEqual(sum(pool.map(worker, range(8))), 3200)

    def test_100_connect_read_close_cycles(self):
        with serve() as server:
            client = LabClient(server.server_address[1], timeout=3)
            try:
                for _ in range(100):
                    client.connect()
                    check_read(client, "010C", bytes.fromhex("410C0C80"))
                    client.close()
                    self.assertIsNone(client.sock)
            finally:
                client.close()

    def test_20_fault_recovery_cycles(self):
        with serve() as server:
            client = LabClient(server.server_address[1], timeout=3)
            try:
                for _ in range(20):
                    server.wire_fault = "truncate"
                    client.connect()
                    with self.assertRaises(LabDisconnected):
                        client.read("010C")
                    self.assertIsNone(client.sock)
                    server.wire_fault = "none"
                    client.connect()
                    check_read(client, "010C", bytes.fromhex("410C0C80"))
                    client.close()
            finally:
                client.close()

    def test_separate_profiles(self):
        with serve(scenario="idle") as idle, serve(scenario="fault") as fault:
            clients = [LabClient(s.server_address[1], timeout=3) for s in (idle, fault)]
            try:
                for client in clients:
                    client.connect()
                for _ in range(50):
                    check_read(clients[0], "0105", bytes.fromhex("41057D"))
                    check_read(clients[1], "0105", bytes.fromhex("410587"))
                    check_read(clients[0], "03", bytes.fromhex("430000"))
                    check_read(clients[1], "03", bytes.fromhex("4301300000"))
            finally:
                for client in clients:
                    client.close()
