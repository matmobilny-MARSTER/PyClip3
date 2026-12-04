"""Reference client for the offline lab; not a production vehicle transport."""
import socket
import time
from elm_sim import READ_COMMANDS

class LabError(Exception):
    pass

class LabTimeout(LabError):
    pass

class LabDisconnected(LabError):
    pass

class LabProtocolError(LabError):
    pass

class LabClient:
    def __init__(self, port, timeout=1.0, max_response=4096):
        if timeout <= 0 or max_response < 16:
            raise ValueError("invalid limits")
        self.port = port
        self.timeout = timeout
        self.max_response = max_response
        self.sock = None

    def close(self):
        if self.sock is not None:
            self.sock.close()
            self.sock = None

    def connect(self):
        self.close()
        try:
            self.sock = socket.create_connection(("127.0.0.1", self.port), self.timeout)
            if self._exchange("ATE0").splitlines() != ["ATE0", "OK"]:
                raise LabProtocolError("unexpected handshake")
        except OSError as exc:
            self.close()
            raise LabDisconnected("connection failed") from exc
        except LabError:
            self.close()
            raise

    def _exchange(self, cmd):
        if self.sock is None:
            raise LabDisconnected("not connected")
        deadline = time.monotonic() + self.timeout
        data = bytearray()
        try:
            self.sock.settimeout(self.timeout)
            self.sock.sendall(cmd.encode("ascii") + b"\r")
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise LabTimeout("deadline exceeded")
                self.sock.settimeout(remaining)
                block = self.sock.recv(min(1024, self.max_response + 1 - len(data)))
                if not block:
                    raise LabDisconnected("EOF before prompt")
                data.extend(block)
                if len(data) > self.max_response:
                    raise LabProtocolError("response exceeds bound")
                if b">" in data:
                    if data[-1:] != b">" or data.count(b">") != 1:
                        raise LabProtocolError("unexpected data after prompt")
                    try:
                        return bytes(data[:-1]).decode("ascii").strip()
                    except UnicodeError as exc:
                        raise LabProtocolError("non-ASCII response") from exc
        except TimeoutError as exc:
            self.close()
            raise LabTimeout("deadline exceeded") from exc
        except OSError as exc:
            self.close()
            raise LabDisconnected("socket failed") from exc
        except LabError:
            self.close()
            raise

    def read(self, command):
        cmd = "".join(command.upper().split())
        if cmd not in READ_COMMANDS:
            raise ValueError("only synthetic read requests permitted")
        answer = self._exchange(cmd)
        if answer in {"NO DATA", "BUS ERROR"}:
            return answer
        try:
            compact = "".join(answer.split())
            if not compact or len(compact) % 2:
                raise ValueError()
            payload = bytes.fromhex(compact)
            prefix = bytes.fromhex("43" if cmd == "03" else "41" + cmd[2:])
            sizes = {"0100": 6, "0105": 3, "010C": 4, "010D": 3}
            if not payload.startswith(prefix):
                raise ValueError()
            if cmd in sizes and len(payload) != sizes[cmd]:
                raise ValueError()
            if cmd == "03" and (len(payload) < 3 or len(payload) % 2 != 1):
                raise ValueError()
            return payload
        except ValueError as exc:
            self.close()
            raise LabProtocolError("invalid simulated OBD response") from exc
