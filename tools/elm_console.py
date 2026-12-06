"""Offline console: synthetic responses only, no hardware transport."""
import re
from collections import deque

# command, Polish label, synthetic response, unit
CATALOG = (
    ("ATI", "Identyfikacja adaptera", "ELM327 SIMULATOR", ""),
    ("ATRV", "Napięcie zasilania", "12.6V", "V"),
    ("ATDP", "Opis protokołu", "ISO 14230-4 (SYMULACJA)", ""),
    ("ATDPN", "Numer protokołu", "5", ""),
    ("0100", "Obsługiwane PID 01–20", "41 00 BE 3E B8 13", ""),
    ("0104", "Obciążenie silnika", "41 04 40", "%"),
    ("0105", "Temperatura płynu", "41 05 7B", "°C"),
    ("010C", "Obroty silnika", "41 0C 0C 80", "rpm"),
    ("010D", "Prędkość pojazdu", "41 0D 00", "km/h"),
    ("010F", "Temperatura powietrza dolotowego", "41 0F 41", "°C"),
    ("0111", "Położenie przepustnicy", "41 11 20", "%"),
    ("03", "Odczyt kodów usterek", "43 00 00", ""),
    ("07", "Odczyt oczekujących kodów usterek", "47 00 00", ""),
    ("0902", "Odczyt VIN", "NO DATA", ""),
)
COMMANDS = {item[0]: item for item in CATALOG}


def normalize(command):
    if not isinstance(command, str) or len(command) > 40:
        raise ValueError("Nieprawidłowe polecenie")
    # Reject control characters and chained requests before normalization.
    if not re.fullmatch(r"[a-zA-Z0-9 ]+", command):
        raise ValueError("Dozwolone są wyłącznie litery, cyfry i spacje")
    return command.upper().replace(" ", "")


def decode(command, response):
    if command not in COMMANDS:
        return "Brak zaufanej definicji"
    if response == "NO DATA":
        return "Brak danych (symulacja)"
    if command.startswith("AT"):
        return response
    if not re.fullmatch(r"(?:[0-9A-Fa-f]{2} )*[0-9A-Fa-f]{2}", response):
        return "Odpowiedź nierozpoznana"
    data = bytes.fromhex(response)
    if command in ("03", "07"):
        if data == bytes([int(command, 16) + 0x40, 0, 0]):
            return "Brak kodów w próbce demonstracyjnej"
        return "Ramka DTC – bez interpretacji"
    if command == "0902":
        return "VIN nie jest dekodowany przez emulator"
    if data[:2] != bytes([0x41, int(command[2:], 16)]):
        return "Odpowiedź nie pasuje do zapytania"
    expected = 4 if command == "010C" else 6 if command == "0100" else 3
    if len(data) != expected:
        return "Nieprawidłowa długość odpowiedzi"
    if command == "0100":
        return "Maska obsługiwanych PID (próbka)"
    a = data[2]
    if command == "010C":
        value = (a * 256 + data[3]) / 4
    elif command in ("0105", "010F"):
        value = a - 40
    elif command in ("0104", "0111"):
        value = a * 100 / 255
    else:
        value = a
    return f"{value:g} {COMMANDS[command][3]}"


class OfflineConsole:
    def __init__(self):
        self.history = deque(maxlen=100)
        self.favorites = set()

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
            raise ValueError("Polecenie spoza katalogu demonstracyjnego")
        _, label, response, _ = COMMANDS[command]
        row = (command, label, response, decode(command, response))
        self.history.append(row)
        return row

    def export(self):
        lines = ["MAT OBD2 – SYMULACJA OFFLINE; dane fikcyjne"]
        for command, label, response, decoded in self.history:
            lines.extend((f"> {command} | {label}", response, decoded))
        return "\n".join(lines)
