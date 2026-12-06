"""Read-only live console; no synthetic responses or transport fallback."""
import re
from collections import deque

CATALOG = (
    ("ATI", "Identyfikacja adaptera", ""),
    ("ATRV", "Napięcie zasilania", "V"),
    ("ATDP", "Opis protokołu", ""),
    ("ATDPN", "Numer protokołu", ""),
    ("0100", "Obsługiwane PID 01–20", ""),
    ("0104", "Obciążenie silnika", "%"),
    ("0105", "Temperatura płynu", "°C"),
    ("010C", "Obroty silnika", "rpm"),
    ("010D", "Prędkość pojazdu", "km/h"),
    ("010F", "Temperatura powietrza dolotowego", "°C"),
    ("0111", "Położenie przepustnicy", "%"),
    ("03", "Odczyt kodów usterek", ""),
    ("07", "Odczyt oczekujących kodów usterek", ""),
)
COMMANDS = {item[0]: item for item in CATALOG}

def normalize(command):
    if not isinstance(command, str) or len(command) > 40 or not re.fullmatch(r"[a-zA-Z0-9 ]+", command):
        raise ValueError("Nieprawidłowe polecenie")
    return command.upper().replace(" ", "")

def decode(command, response):
    if command not in COMMANDS:
        return "Brak zaufanej definicji"
    lines = [x.strip() for x in response.replace("\r", "\n").split("\n") if x.strip()]
    lines = [x for x in lines if x.upper().replace(" ", "") != command]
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
        return "Ramka DTC – wymaga parsera właściwego protokołu"
    if data[:2] != bytes([0x41, int(command[2:], 16)]):
        return "Odpowiedź nie pasuje do zapytania"
    expected = 4 if command == "010C" else 6 if command == "0100" else 3
    if len(data) != expected:
        return "Nieprawidłowa długość odpowiedzi"
    if command == "0100":
        return "Maska obsługiwanych PID"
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
        row = (command, label, response, decode(command, response))
        self.history.append(row)
        return row

    def export(self):
        lines = ["MAT OBD2 – odpowiedzi rzeczywistego adaptera (nie potwierdzają tożsamości ECU)"]
        for command, label, response, decoded in self.history:
            lines.extend((f"> {command} | {label}", response, decoded))
        return "\n".join(lines)
