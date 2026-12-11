"""Read-only live console; no synthetic responses or transport fallback."""
import re
from collections import deque
from tools.clio_fault_catalog import describe_fault

CATALOG = (
    ("ATI", "Identyfikacja adaptera", ""),
    ("ATRV", "Napięcie zasilania", "V"),
    ("ATDP", "Opis protokołu", ""),
    ("ATDPN", "Numer protokołu", ""),
    ("0100", "Obsługiwane PID 01–20", ""),
    ("0104", "Obciążenie silnika", "%"),
    ("0105", "Temperatura płynu", "°C"),
    ("010B", "Ciśnienie w kolektorze MAP", "kPa"),
    ("010C", "Obroty silnika", "rpm"),
    ("010D", "Prędkość pojazdu", "km/h"),
    ("010F", "Temperatura powietrza dolotowego", "°C"),
    ("0111", "Położenie przepustnicy", "%"),
    ("03", "Odczyt kodów usterek", ""),
    ("07", "Odczyt oczekujących kodów usterek", ""),
    ("0900", "Obsługiwane informacje pojazdu", ""),
    ("0902", "VIN", ""),
    ("0904", "Identyfikator kalibracji", ""),
)
COMMANDS = {item[0]: item for item in CATALOG}

def normalize(command):
    if not isinstance(command, str) or len(command) > 40 or not re.fullmatch(r"[a-zA-Z0-9 ]+", command):
        raise ValueError("Nieprawidłowe polecenie")
    return command.upper().replace(" ", "")

def decode_dtc(command, data, protocol):
    service = int(command, 16)
    if len(data) == 3 and data[:2] == bytes((0x7F, service)):
        if data[2] == 0x11:
            return "Usługa nieobsługiwana (NRC 11)"
        return f"Odpowiedź negatywna ECU (NRC {data[2]:02X})"
    if not re.fullmatch(r"A?[345]", (protocol or "").strip().upper()):
        return "Ramka DTC – niepotwierdzony protokół ISO/KWP"
    if len(data) < 3 or data[0] != service + 0x40 or (len(data) - 1) % 2:
        return "Nieprawidłowa ramka DTC – wynik nieustalony"
    codes = []
    for a, b in zip(data[1::2], data[2::2]):
        if a or b:
            code = f"{'PCBU'[a >> 6]}{(a >> 4) & 3}{a & 15:X}{b:02X}"
            if code not in codes:
                codes.append(code)
    return "Brak kodów DTC (0)" if not codes else f"Kody DTC ({len(codes)}): " + ", ".join(codes)

def legacy_identity(command, lines, protocol):
    if not re.fullmatch(r"A?[345]", (protocol or "").strip().upper()):
        return "Niepotwierdzony format identyfikacji ISO/KWP"
    prefix = bytes((0x49, int(command[2:], 16)))
    frames = []
    try:
        for line in lines:
            if not re.fullmatch(r"[0-9a-fA-F ]+", line):
                raise ValueError()
            frames.append(bytes.fromhex(line))
    except ValueError:
        return "Nieprawidłowe dane identyfikacyjne"
    count = 5 if command == "0902" else 4
    if len(frames) != count or any(len(f) != 7 or f[:2] != prefix or f[2] != i
                                   for i, f in enumerate(frames, 1)):
        return "Niepełna lub niejednoznaczna identyfikacja"
    data = b"".join(f[3:] for f in frames)
    if command == "0902":
        if data[:3] != b"\x00" * 3 or not re.fullmatch(rb"[A-HJ-NPR-Z0-9]{17}", data[3:]):
            return "Nieprawidłowy format VIN"
        return "VIN: " + data[3:].decode("ascii")
    data = data.rstrip(b"\x00 ")
    if not data or any(not 32 <= b < 127 for b in data):
        return "Nieprawidłowy identyfikator kalibracji"
    return "CALID: " + data.decode("ascii")

def mask_pids(data):
    mask = int.from_bytes(data, "big")
    return [f"{i:02X}" for i in range(1, 33) if mask & (1 << (32-i))]

def decode(command, response, protocol=None):
    if command not in COMMANDS:
        return "Brak zaufanej definicji"
    lines = [x.strip() for x in response.replace("\r", "\n").split("\n") if x.strip()]
    lines = [x for x in lines if x.upper().replace(" ", "") != command
             and x.upper() not in ("BUS INIT: OK", "SEARCHING...", "SEARCHING…")]
    if command in ("0902", "0904") and len(lines) > 1:
        return legacy_identity(command, lines, protocol)
    if len(lines) != 1:
        return "Odpowiedź wielowierszowa lub pusta – bez dekodowania"
    line = lines[0]
    if line.upper() in ("NO DATA", "UNABLE TO CONNECT", "STOPPED", "BUS ERROR", "?", "CAN ERROR"):
        return "Status adaptera: " + line
    if command.startswith("AT"):
        return line
    if not re.fullmatch(r"[0-9a-fA-F ]+", line):
        return "Odpowiedź nierozpoznana"
    try:
        data = bytes.fromhex(line)
    except ValueError:
        return "Nieprawidłowe HEX"
    if command in ("03", "07"):
        return decode_dtc(command, data, protocol)
    if command.startswith("09"):
        if len(data) == 3 and data[:2] == b"\x7f\x09":
            return "Usługa nieobsługiwana (NRC 11)" if data[2] == 0x11 else f"Odpowiedź negatywna ECU (NRC {data[2]:02X})"
        if command == "0900":
            if len(data) != 6 or data[:2] != b"\x49\x00":
                return "Nieprawidłowa maska informacji pojazdu"
            return "Obsługiwane informacje: " + (", ".join(mask_pids(data[2:])) or "brak")
        return legacy_identity(command, lines, protocol)
    if data[:2] != bytes([0x41, int(command[2:], 16)]):
        return "Odpowiedź nie pasuje do zapytania"
    expected = 4 if command == "010C" else 6 if command == "0100" else 3
    if len(data) != expected:
        return "Nieprawidłowa długość odpowiedzi"
    if command == "0100":
        supported = mask_pids(data[2:])
        return "Obsługiwane PID: " + (", ".join(supported) or "brak")
    a = data[2]
    if command == "010C":
        value = (a * 256 + data[3]) / 4
    elif command in ("0105", "010F"):
        value = a - 40
    elif command in ("0104", "0111"):
        value = a * 100 / 255
    else:
        value = a
    return f"{value:g} {COMMANDS[command][2]}"

class LiveConsole:
    def __init__(self):
        self.history = deque(maxlen=100)
        self.favorites = set()
        self.transport = None
        self.protocol = None
        self.ecu_responds = False

    def suggestions(self, query=""):
        query = query.strip().casefold()
        code = query.replace(" ", "")
        matches = [item for item in CATALOG
                   if code in item[0].casefold() or query in item[1].casefold()]
        return sorted(matches, key=lambda item: item[0] not in self.favorites)

    def toggle_favorite(self, command):
        command = normalize(command)
        if command not in COMMANDS:
            raise ValueError("Nieznane polecenie")
        if command in self.favorites:
            self.favorites.remove(command)
        else:
            self.favorites.add(command)

    def execute(self, command):
        command = normalize(command)
        if command not in COMMANDS:
            raise ValueError("Polecenie spoza zweryfikowanego katalogu odczytu")
        if self.transport is None:
            raise ValueError("Brak połączenia z adapterem")
        response = self.transport.query(command)
        if not isinstance(response, str) or len(response) > 8192:
            raise ValueError("Nieprawidłowa odpowiedź adaptera")
        _, label, _ = COMMANDS[command]
        decoded = decode(command, response, self.protocol)
        if command == "ATDPN":
            self.protocol = decoded if re.fullmatch(r"A?[0-9A-C]", decoded.upper()) else None
        if command == "0100":
            self.ecu_responds = decoded.startswith("Obsługiwane PID:")
        row = (command, label, response, decoded)
        self.history.append(row)
        return row

    def scan_faults(self):
        self.ecu_responds = False
        self.protocol = None
        probe = self.execute("0100")
        if not self.ecu_responds:
            return "Brak potwierdzenia komunikacji z ECU: " + probe[3]
        protocol = self.execute("ATDPN")
        stored = self.execute("03")
        pending = self.execute("07")
        return ("Silnik • standard OBD2 (nie pełny skan Renault)\n"
                + "Protokół: " + protocol[3] + "\n"
                + "Zapisane: " + self.fault_details(stored[3]) + "\n"
                + "Oczekujące: " + self.fault_details(pending[3]))

    @staticmethod
    def fault_details(decoded):
        if not decoded.startswith("Kody DTC ("):
            return decoded
        codes = decoded.split(": ", 1)[1].split(", ")
        labels = []
        for code in codes:
            desc = describe_fault("engine", code)
            labels.append(code + " — " + (desc["label"] if desc else "Brak zweryfikowanego opisu"))
        return decoded + "\n" + "\n".join(labels)

    def scan_parameters(self):
        probe = self.execute("0100")
        if not self.ecu_responds:
            return "Brak potwierdzenia komunikacji z ECU: " + probe[3]
        supported = set(probe[3].split(": ", 1)[1].split(", "))
        result = ["Silnik • pojedynczy odczyt parametrów OBD2"]
        for command, label, _unit in CATALOG:
            if command.startswith("01") and command != "0100" and command[2:] in supported:
                row = self.execute(command)
                result.append(label + ": " + row[3])
        return "\n".join(result)

    def scan_identity(self):
        self.protocol = None
        probe = self.execute("0100")
        if not self.ecu_responds:
            return "Brak potwierdzenia komunikacji z ECU: " + probe[3]
        proto = self.execute("ATDPN")[3]
        result = ["Protokół: " + proto, "Rodzina / program / VDIAG: nieustalone"]
        if not re.fullmatch(r"A?[345]", self.protocol or ""):
            return "\n".join(result + ["Format identyfikacji tego protokołu niezakwalifikowany"])
        info = self.execute("0900")[3]
        result.append(info)
        if info.startswith("Obsługiwane informacje: "):
            supported = set(info.split(": ", 1)[1].split(", "))
            for pid in ("02", "04"):
                if pid in supported:
                    result.append(self.execute("09" + pid)[3])
        return "\n".join(result)

    def export(self):
        lines = ["MAT OBD2 – odpowiedzi rzeczywistego adaptera (nie potwierdzają tożsamości ECU)"]
        for command, label, response, decoded in self.history:
            lines.extend((f"> {command} | {label}", response, decoded))
        return "\n".join(lines)
