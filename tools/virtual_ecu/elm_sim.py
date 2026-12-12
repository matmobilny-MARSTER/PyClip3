"""Offline synthetic ELM/OBD emulator. No hardware transport or ECU writes."""
import argparse
import re
import socketserver
import time
from dataclasses import dataclass
if __package__:
    from .replay import READ_COMMANDS, Replay
else:
    from replay import READ_COMMANDS, Replay

# Entirely fictional fixtures; not extracted Renault specifications.
@dataclass(frozen=True)
class Profile:
    rpm: int
    speed: int
    coolant: int
    dtc: str

PROFILES = {
    "idle": Profile(800, 0, 85, "43 00 00"),
    "driving": Profile(2400, 50, 90, "43 00 00"),
    "fault": Profile(800, 0, 95, "43 01 30 00 00"),
}

def kwp_frames(response, address):
    """Wrap synthetic payloads as physical ISO 14230 frames for ATH1 tests."""
    frames = []
    for line in response.split("\r"):
        if not re.fullmatch(r"(?:[0-9A-F]{2} ?)+", line):
            frames.append(line)
            continue
        payload = bytes.fromhex(line)
        length = len(payload)
        header = bytes((0x80 | (length if length < 64 else 0), 0xF1, int(address, 16)))
        if length >= 64:
            header += bytes((length,))
        frame = header + payload
        frames.append((frame + bytes((sum(frame) & 0xFF,))).hex(" ").upper())
    return "\r".join(frames)


class ElmSession:
    def __init__(self, scenario="idle", replay=None, kwp=None):
        self.profile = PROFILES.get(scenario, PROFILES["idle"])
        self.scenario = scenario
        self.replay = replay.cursor() if replay is not None else None
        self.kwp = kwp
        self.reset()

    def reset(self):
        self.echo = True
        self.spaces = True
        self.linefeeds = False
        self.headers = False
        self.previous = ""
        self.protocol = "0"
        self.address = None
        self.started = False

    def kwp_reply(self, command):
        if command in ("ATPC", "ATSP4", "ATSP5"):
            self.started = False
            if command != "ATPC":
                self.protocol = command[-1]
            return "OK"
        if re.fullmatch(r"ATSH81[0-9A-F]{2}F1", command):
            self.address = command[6:8]
            return "OK"
        if command in ("ATFI", "ATSI"):
            self.started = self.address in self.kwp and self.protocol == ("5" if command == "ATFI" else "4")
            return "BUS INIT: OK" if self.started else "BUS INIT: ERROR"
        if command in ("ATIB10", "ATSTFA", "ATAT0") or re.fullmatch(r"ATIIA[0-9A-F]{2}", command):
            return "OK"
        if re.fullmatch(r"81|10C0|10A0|17FF00|21[0-9A-F]{2}|22[0-9A-F]{4}", command):
            if not self.started:
                return "NO DATA"
            response = self.kwp[self.address].get(
                command, {"81": "C1", "10C0": "50 C0", "10A0": "50 A0"}.get(command, "NO DATA"))
            return kwp_frames(response, self.address) if self.headers else response
        return None

    def reply(self, raw):
        cmd = "".join(raw.upper().split())
        if not cmd:
            cmd = self.previous
        if not cmd:
            return b">"
        self.previous = cmd
        echo = self.echo
        if cmd in ("ATZ", "ATWS"):
            self.reset()
            answer = "ELM327 v1.5 SIMULATED"
        elif cmd == "ATI":
            answer = "ELM327 v1.5 SIMULATED"
        elif cmd in ("ATE0", "ATE1", "ATL0", "ATL1", "ATS0", "ATS1", "ATH0", "ATH1"):
            attr = {"E":"echo", "L":"linefeeds", "S":"spaces", "H":"headers"}[cmd[2]]
            setattr(self, attr, cmd[-1] == "1")
            answer = "OK"
        elif cmd in ("ATD",):
            self.reset()
            answer = "OK"
        elif cmd == "ATSP0":
            self.protocol = "0"
            answer = "OK"
        elif cmd == "ATDP":
            answer = "AUTO, ISO 14230-4 (SIMULATED)"
        elif cmd == "ATDPN":
            answer = "A5"
        elif cmd == "ATRV":
            answer = "13.8V"
        elif self.kwp is not None and (frame := self.kwp_reply(cmd)) is not None:
            answer = frame
        else:
            p = self.profile
            rpm = p.rpm * 4
            data = {
                "0100": "41 00 08 18 00 00",
                "0105": f"41 05 {p.coolant + 40:02X}",
                "010C": f"41 0C {rpm >> 8:02X} {rpm & 255:02X}",
                "010D": f"41 0D {p.speed:02X}",
                "03": p.dtc,
            }
            if self.replay is not None and cmd in READ_COMMANDS:
                answer = "NO DATA" if self.headers else self.replay.next(cmd)
                if not self.spaces and answer not in ("NO DATA", "BUS ERROR"):
                    answer = answer.replace(" ", "")
            elif self.scenario == "no-data" and cmd in data:
                answer = "NO DATA"
            elif self.scenario == "bus-error" and cmd in data:
                answer = "BUS ERROR"
            elif cmd in data:
                answer = data[cmd]
                # No invented physical ECU addresses or transport frames.
                if self.headers:
                    answer = "NO DATA"
                elif not self.spaces:
                    answer = answer.replace(" ", "")
            else:
                answer = "?"
        sep = "\r\n" if self.linefeeds else "\r"
        return ((cmd + sep if echo else "") + answer + sep + ">").encode("ascii")

# Transport faults apply only to the explicitly simulated read requests.
WIRE_FAULTS = ("none", "delay", "fragment", "truncate", "disconnect", "malformed", "oversize")

class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        session = ElmSession(self.server.scenario, self.server.replay, self.server.kwp)
        self.request.settimeout(15)
        buf = bytearray()
        try:
            while True:
                block = self.request.recv(1024)
                if not block:
                    return
                for c in block:
                    if c == 13:
                        raw = buf.decode("ascii", "replace")
                        buf.clear()
                        normalized = "".join(raw.upper().split()) or session.previous
                        response = session.reply(raw)
                        fault = self.server.wire_fault if normalized in READ_COMMANDS else "none"
                        if fault == "delay":
                            time.sleep(self.server.delay_seconds)
                        elif fault == "disconnect":
                            return
                        elif fault == "truncate":
                            self.request.sendall(response[:-1])
                            return
                        elif fault == "malformed":
                            response = b"NOT HEX\r>"
                        elif fault == "oversize":
                            response = b"X" * 8192 + b">"
                        if fault == "fragment":
                            for i in range(0, len(response), 2):
                                self.request.sendall(response[i:i+2])
                                time.sleep(0.002)
                        else:
                            self.request.sendall(response)
                    elif c != 10:
                        if len(buf) >= 512:
                            return
                        buf.append(c)
        except (TimeoutError, ConnectionError):
            return

class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    def __init__(self, port=0, scenario="idle", wire_fault="none", delay_seconds=0.25, replay=None, kwp=None):
        if scenario not in (*PROFILES, "no-data", "bus-error"):
            raise ValueError("unknown scenario")
        if wire_fault not in WIRE_FAULTS:
            raise ValueError("unknown wire fault")
        if not 0 <= delay_seconds <= 5:
            raise ValueError("delay out of range")
        self.scenario = scenario
        self.replay = replay
        self.kwp = kwp
        self.wire_fault = wire_fault
        self.delay_seconds = delay_seconds
        super().__init__(("127.0.0.1", port), Handler)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=35000)
    parser.add_argument("--scenario", choices=[*PROFILES, "no-data", "bus-error"], default="idle")
    parser.add_argument("--wire-fault", choices=WIRE_FAULTS, default="none")
    parser.add_argument("--delay-seconds", type=float, default=0.25)
    parser.add_argument("--replay", help="local normalized read-only fixture JSON")
    args = parser.parse_args()
    replay = Replay.load(args.replay) if args.replay else None
    with Server(args.port, args.scenario, args.wire_fault, args.delay_seconds, replay) as server:
        print(f"Virtual ECU on {server.server_address}", flush=True)
        server.serve_forever()
