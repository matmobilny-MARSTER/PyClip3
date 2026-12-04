"""Offline synthetic ELM/OBD emulator. No hardware transport or ECU writes."""
import argparse
import socketserver
from dataclasses import dataclass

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
class ElmSession:
    def __init__(self, scenario="idle"):
        self.profile = PROFILES.get(scenario, PROFILES["idle"])
        self.scenario = scenario
        self.reset()

    def reset(self):
        self.echo = True
        self.spaces = True
        self.linefeeds = False
        self.headers = False
        self.previous = ""
        self.protocol = "0"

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
            if self.scenario == "no-data" and cmd in data:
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

class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        session = ElmSession(self.server.scenario)
        self.request.settimeout(15)
        buf = bytearray()
        try:
            while True:
                block = self.request.recv(1024)
                if not block:
                    return
                for c in block:
                    if c == 13:
                        self.request.sendall(session.reply(buf.decode("ascii", "replace")))
                        buf.clear()
                    elif c != 10:
                        if len(buf) >= 512:
                            return
                        buf.append(c)
        except (TimeoutError, ConnectionError):
            return

class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    def __init__(self, port=0, scenario="idle"):
        self.scenario = scenario
        super().__init__(("127.0.0.1", port), Handler)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=35000)
    parser.add_argument("--scenario", choices=[*PROFILES, "no-data", "bus-error"], default="idle")
    args = parser.parse_args()
    with Server(args.port, args.scenario) as server:
        print(f"Virtual ECU on {server.server_address}", flush=True)
        server.serve_forever()
