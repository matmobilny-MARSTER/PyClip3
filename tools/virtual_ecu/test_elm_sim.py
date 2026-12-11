import socket
import threading
import unittest
from elm_sim import ElmSession, Server

class SessionTests(unittest.TestCase):
    def session(self, scenario="idle"):
        s = ElmSession(scenario)
        self.assertIn(b"OK", s.reply("ATE0"))
        return s

    def test_idle(self):
        s = self.session()
        self.assertEqual(s.reply("010C"), b"41 0C 0C 80\r>")
        self.assertEqual(s.reply("010D"), b"41 0D 00\r>")
        self.assertEqual(s.reply("0105"), b"41 05 7D\r>")
        self.assertEqual(s.reply("0100"), b"41 00 08 18 00 00\r>")

    def test_driving(self):
        s = self.session("driving")
        self.assertEqual(s.reply("010C"), b"41 0C 25 80\r>")
        self.assertEqual(s.reply("010D"), b"41 0D 32\r>")

    def test_fault(self):
        self.assertEqual(self.session("fault").reply("03"), b"43 01 30 00 00\r>")

    def test_bus_errors(self):
        for scenario, expected in [("no-data", b"NO DATA\r>"), ("bus-error", b"BUS ERROR\r>")]:
            with self.subTest(scenario=scenario):
                self.assertEqual(self.session(scenario).reply("010C"), expected)

    def test_unknown_commands_rejected(self):
        s = self.session()
        for cmd in ["04", "2E0000", "3101", "2701", "ATSH123", "UNKNOWN"]:
            with self.subTest(cmd=cmd):
                self.assertEqual(s.reply(cmd), b"?\r>")

    def test_formatting_reset_repeat(self):
        s = self.session()
        s.reply("ATS0")
        self.assertEqual(s.reply("01 0c"), b"410C0C80\r>")
        self.assertEqual(s.reply(""), b"410C0C80\r>")
        s.reply("ATL1")
        self.assertEqual(s.reply("010D"), b"410D00\r\n>")
        s.reply("ATZ")
        self.assertEqual(s.reply("010D"), b"010D\r41 0D 00\r>")

    def test_header_mode_not_claimed(self):
        s = self.session()
        self.assertEqual(s.reply("ATH1"), b"OK\r>")
        self.assertEqual(s.reply("010C"), b"NO DATA\r>")

class TCPTests(unittest.TestCase):
    def test_socket_fragmentation_and_isolation(self):
        with Server(scenario="idle") as srv:
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                def receive(sock):
                    out = bytearray()
                    while not out.endswith(b">"):
                        chunk = sock.recv(1)
                        if not chunk:
                            self.fail("closed before prompt")
                        out.extend(chunk)
                    return bytes(out)
                with socket.create_connection(srv.server_address, timeout=2) as a:
                    a.sendall(b"AT")
                    a.sendall(b"E0\r010C\r")
                    self.assertEqual(receive(a), b"ATE0\rOK\r>")
                    self.assertEqual(receive(a), b"41 0C 0C 80\r>")
                with socket.create_connection(srv.server_address, timeout=2) as b:
                    b.sendall(b"010D\r")
                    self.assertEqual(receive(b), b"010D\r41 0D 00\r>")
            finally:
                srv.shutdown()
                t.join(timeout=3)

if __name__ == "__main__":
    unittest.main()
