"""Read-only live console; no synthetic responses or transport fallback."""
import re
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from time import monotonic
from tools.clio_fault_catalog import describe_fault

from threading import RLock
from tools.obd_parameters import MASKS, PARAMETERS, STATUS, describe_status, numeric_value

CATALOG = (
    ("ATI", "Identyfikacja adaptera", ""),
    ("STI", "Identyfikacja firmware ST", ""),
    ("STIX", "Rozszerzona identyfikacja firmware ST", ""),
    ("STDI", "Identyfikator modelu adaptera ST", ""),
    ("STMFR", "Producent zgłaszany przez adapter ST", ""),
    ("ATRV", "Napięcie zasilania", "V"),
    ("ATDP", "Opis protokołu", ""),
    ("ATDPN", "Numer protokołu", ""),
    ("0100", "Obsługiwane PID 01–20", ""),
    *((cmd, row[0], row[1]) for cmd, row in PARAMETERS.items()),
    *((cmd, row[0], "") for cmd, row in STATUS.items()),
    ("03", "Odczyt kodów usterek", ""),
    ("07", "Odczyt oczekujących kodów usterek", ""),
    ("0900", "Obsługiwane informacje pojazdu", ""),
    ("0902", "VIN", ""),
    ("0904", "Identyfikator kalibracji", ""),
)
COMMANDS = {item[0]: item for item in CATALOG}
INITIALIZE = ("ATZ", "ATE0", "ATL0", "ATH0", "ATSP0")
ADAPTER_ERRORS = {"NO DATA", "UNABLE TO CONNECT", "STOPPED", "BUS ERROR", "?",
                  "CAN ERROR", "BUS INIT: ERROR", "ERROR", "BUFFER FULL"}
ST_COMMANDS = ("STI", "STIX", "STDI", "STMFR")


@dataclass(frozen=True)
class AdapterProfile:
    name: str
    minimum_poll_seconds: float


ELM_PROFILE = AdapterProfile("ELM327", 0.7)
VLINKER_MC = AdapterProfile("vLinker MC Bluetooth Classic", 0.55)


def select_profile(identity, transport, evidence):
    # A name alone does not enable vLinker tuning or any special commands.
    descriptor = " ".join((identity, evidence.get("STI", ""), evidence.get("STDI", "")))
    if (transport == "Bluetooth" and re.search(r"(?i)\bvlinker[ _-]*mc\b(?!\s*\+)", descriptor)
            and "STI" in evidence):
        return VLINKER_MC
    return ELM_PROFILE


PROTOCOLS = {"3": "ISO 9141-2", "4": "ISO 14230-4 KWP2000 (Slow Init)",
             "5": "ISO 14230-4 KWP2000 (Fast Init)"}


def response_lines(command, response):
    lines = [x.strip() for x in response.replace("\r", "\n").split("\n") if x.strip()]
    return [x for x in lines if x.upper().replace(" ", "") != command
            and x.upper() not in ("BUS INIT: OK", "SEARCHING...", "SEARCHING…")]


def payload_bytes(line):
    if not re.fullmatch(r"[0-9a-fA-F ]+", line):
        return None
    try:
        return bytes.fromhex(line)
    except ValueError:
        return None


def mode01_payload(command, response):
    lines = response_lines(command, response)
    data = payload_bytes(lines[0]) if len(lines) == 1 else None
    if data and data.startswith(bytes((0x41, int(command[2:], 16)))):
        return data[2:]
    return None


def adapter_family(identity="", device_label=""):
    """Classification of reported strings, not authentication of hardware."""
    reported = (str(identity) + " " + str(device_label)).casefold()
    if "vlinker" in reported or "vgate" in reported:
        return "Vgate/vLinker (deklarowany)"
    if "obdlink" in reported or re.search(r"\bstn\d+", reported):
        return "OBDLink/STN (deklarowany)"
    if "elm327" in reported or "elm329" in reported:
        return "ELM (deklarowany)"
    return "Nieustalony adapter"


def st_firmware(command, response):
    lines = response_lines(command, response)
    if len(lines) != 1 or lines[0].upper() in ADAPTER_ERRORS or lines[0].upper() == "OK":
        return None
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._+()/\[\]\-]{0,127}", lines[0]):
        return None
    # Accept an explicit firmware identifier, not arbitrary text or hexadecimal ECU frames.
    if not re.search(r"(?i)\b(?:STN\d+|vlinker|vgate|obdlink|v\d+\.\d+)", lines[0]):
        return None
    return lines[0]



def st_reply(command, response):
    if command in ("STI", "STIX"):
        return st_firmware(command, response)
    lines = response_lines(command, response)
    if len(lines) != 1 or lines[0].upper() in ADAPTER_ERRORS | {"OK", "N/A"}:
        return None
    line = lines[0]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._+()/&\-]{1,95}", line):
        return None
    if not re.search(r"[A-Za-z]{2}", line) or payload_bytes(line) is not None:
        return None
    return line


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
        if not data.strip(b"\x00 \xff") or data[3:] == b"0" * 17:
            return "VIN niedostępny • pusta odpowiedź ECU"
        if data[:3] != b"\x00" * 3 or not re.fullmatch(rb"[A-HJ-NPR-Z0-9]{17}", data[3:]):
            return "Nieprawidłowy format VIN"
        return "VIN: " + data[3:].decode("ascii")
    data = data.rstrip(b"\x00 ")
    if not data or any(not 32 <= b < 127 for b in data):
        return "Nieprawidłowy identyfikator kalibracji"
    return "CALID: " + data.decode("ascii")

def mask_pids(data, base=0):
    mask = int.from_bytes(data, "big")
    return [f"{base + i:02X}" for i in range(1, 33)
            if base + i <= 255 and mask & (1 << (32 - i))]


def decode(command, response, protocol=None):
    if command not in COMMANDS and not re.fullmatch(r"01[0-9A-F]{2}", command):
        return "Brak zaufanej definicji"
    lines = response_lines(command, response)
    if command in ST_COMMANDS:
        reply = st_reply(command, response)
        if reply is not None:
            return reply
        if [line.upper() for line in lines] == ["?"]:
            return "Polecenie nieobsługiwane"
        return f"Brak potwierdzonej odpowiedzi {command}"
    if command.startswith("AT"):
        lines = list(dict.fromkeys(lines))
    if command in ("0902", "0904") and len(lines) > 1:
        return legacy_identity(command, lines, protocol)
    if len(lines) != 1:
        return "Odpowiedź wielowierszowa lub pusta – bez dekodowania"
    line = lines[0]
    if line.upper() in ADAPTER_ERRORS:
        return "Status adaptera: " + line
    if command.startswith("AT"):
        return line
    if not re.fullmatch(r"[0-9a-fA-F ]+", line):
        return "Odpowiedź nierozpoznana"
    data = payload_bytes(line)
    if data is None:
        return "Nieprawidłowe HEX"
    if command in ("03", "07"):
        return decode_dtc(command, data, protocol)
    if len(data) == 3 and data[:2] == bytes((0x7F, int(command[:2], 16))):
        if data[2] == 0x11:
            return "Usługa nieobsługiwana (NRC 11)"
        if data[2] == 0x12:
            return "Żądanie nieobsługiwane (NRC 12)"
        return f"Odpowiedź negatywna ECU (NRC {data[2]:02X})"
    if command.startswith("09"):
        if command == "0900":
            if data[:2] != b"\x49\x00":
                return "Brak odpowiedzi na maskę OBD2 09 00 • użyj identyfikacji Renault"
            mask = data[2:]
            if len(mask) == 5 and mask[0] == 1 and re.fullmatch(r"A?[345]", protocol or ""):
                mask = mask[1:]
            if len(mask) != 4:
                return "ECU nie zwrócił kompletnej maski OBD2 09 00"
            return "Obsługiwane informacje: " + (", ".join(mask_pids(mask)) or "brak")
        return legacy_identity(command, lines, protocol)
    if data[:2] != bytes([0x41, int(command[2:], 16)]):
        return "Odpowiedź nie pasuje do zapytania"
    payload = data[2:]
    if command in MASKS:
        if len(payload) != 4:
            return "Nieprawidłowa długość odpowiedzi"
        supported = mask_pids(payload, int(command[2:], 16))
        return "Obsługiwane PID: " + (", ".join(supported) or "brak")
    if command in STATUS:
        if len(payload) != STATUS[command][1]:
            return "Nieprawidłowa długość odpowiedzi"
        return describe_status(command, payload)
    if command in PARAMETERS:
        value = numeric_value(command, payload)
        if value is None:
            return "Nieprawidłowa długość odpowiedzi"
        return f"{value:g} {PARAMETERS[command][1]}"
    if not payload:
        return "Nieprawidłowa długość odpowiedzi"
    return "Dane surowe: " + payload.hex(" ").upper()


class LiveConsole:
    def __init__(self, trace_path=None):
        self.history = deque(maxlen=100)
        self.favorites = set()
        self.transport = None
        self.protocol = None
        self.ecu_responds = False
        self.lock = RLock()
        self.adapter_label = ""
        self.adapter_identity = ""
        self.st_identity = None
        self.adapter_transport = ""
        self.evidence = {}
        self.profile = ELM_PROFILE
        self.trace_path = trace_path
        self.trace_started = False
        self.trace_error = False
        self.latencies = deque(maxlen=32)
        self.link_errors = 0
        self.connection_id = 0

    def attach(self, transport, device_label="", transport_kind=""):
        with self.lock:
            self.transport = transport
            self.adapter_label = str(device_label)[:256]
            self.adapter_transport = transport_kind
            self.adapter_identity = ""
            self.st_identity = None
            self.evidence.clear()
            self.profile = ELM_PROFILE
            self.latencies.clear()
            self.link_errors = 0
            self.connection_id += 1
            try:
                self.initialize_obd()
                identity = self.execute("ATI")[3]
                if not identity or identity.startswith(("Status adaptera:", "Odpowiedź wielowierszowa")):
                    raise ValueError("Brak identyfikacji adaptera ELM327")
                self.adapter_identity = identity
                self.execute("STI")
                if self.st_identity:
                    self.execute("STDI")
                self.probe()
                return identity
            except Exception:
                self.detach()
                raise

    def initialize_obd(self):
        for command in INITIALIZE:
            response = self._query(command)
            lines = response_lines(command, response)
            if command == "ATZ":
                if not lines or any(line.upper() in ADAPTER_ERRORS for line in lines):
                    raise ValueError("Adapter nie odpowiedział na reset ELM327")
            elif [line.upper() for line in lines] != ["OK"]:
                raise ValueError(f"Adapter odrzucił inicjalizację {command}")

    def restore_obd(self):
        with self.lock:
            self.initialize_obd()
            self.probe()


    def detach(self):
        with self.lock:
            self.transport = None
            self.adapter_label = ""
            self.adapter_identity = ""
            self.st_identity = None
            self.adapter_transport = ""
            self.evidence.clear()
            self.profile = ELM_PROFILE
            self.protocol = None
            self.ecu_responds = False

    def probe(self, protocol=True):
        self.ecu_responds = False
        if protocol:
            self.protocol = None
        row = self.execute("0100")
        if self.ecu_responds and protocol:
            self.execute("ATDPN")
        return row

    def adapter_description(self):
        with self.lock:
            family = adapter_family(self.adapter_identity, self.adapter_label)
            capabilities = ", ".join(sorted(self.evidence)) or "podstawowe AT"
            firmware = self.st_identity or self.adapter_identity
            protocol = self.protocol_label()
            return (f"{family} • profil {self.profile.name}\n{firmware} • {capabilities} • {protocol}"
                    f"\n{self.link_quality()}")

    def link_quality(self):
        samples = sorted(self.latencies)
        if not samples:
            return "Brak udanych wymian z adapterem"
        median = samples[len(samples) // 2]
        return (f"Czas odpowiedzi adaptera {median:.0f} ms • "
                f"{len(samples)} ostatnich wymian • błędy transportu {self.link_errors}")

    def trace(self, command, reply, elapsed, address, error=False):
        if self.trace_path is None:
            return
        try:
            self.trace_path.parent.mkdir(parents=True, exist_ok=True)
            mode = "a" if self.trace_started else "w"
            with self.trace_path.open(mode, encoding="utf-8") as stream:
                date = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
                context = f" • KWP {address}" if address else ""
                marker = "! " if error else ""
                stream.write(f"{date} • {elapsed:.0f} ms{context}\n> {command}\n{marker}{reply}\n\n")
            self.trace_started = True
        except OSError:
            self.trace_error = True

    def protocol_label(self):
        code = (self.protocol or "").removeprefix("A")
        return PROTOCOLS.get(code, code or "nieustalony")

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

    def _query(self, command, address=None):
        if self.transport is None:
            raise ValueError("Brak połączenia z adapterem")
        start = monotonic()
        try:
            response = self.transport.query(command)
            if not isinstance(response, str) or len(response) > 8192:
                raise ValueError("Nieprawidłowa odpowiedź adaptera")
        except Exception as exc:
            self.link_errors += 1
            self.trace(command, str(exc), (monotonic() - start) * 1000, address, error=True)
            raise
        elapsed = (monotonic() - start) * 1000
        self.latencies.append(elapsed)
        self.trace(command, response, elapsed, address)
        return response

    def execute(self, command):
        command = normalize(command)
        if command not in COMMANDS:
            raise ValueError("Polecenie spoza zweryfikowanego katalogu odczytu")
        return self._execute(command)

    def _execute(self, command):
        with self.lock:
            response = self._query(command)
            label = COMMANDS.get(command, (command, "PID " + command[2:]))[1]
            decoded = decode(command, response, self.protocol)
            if command in ST_COMMANDS:
                reply = st_reply(command, response)
                if reply is not None:
                    self.evidence[command] = reply
                else:
                    self.evidence.pop(command, None)
                self.st_identity = self.evidence.get("STI")
                self.profile = select_profile(self.adapter_identity, self.adapter_transport, self.evidence)
            if command == "ATDPN":
                code = decoded.upper()
                self.protocol = code if re.fullmatch(r"A?[1-9A-C]", code) else None
            if command == "0100":
                self.ecu_responds = decoded.startswith("Obsługiwane PID:")
            row = (command, label, response, decoded)
            self.history.append(row)
            return row

    def scan_faults(self, probe=None):
        with self.lock:
            if probe is None:
                probe = self.probe()
            if not self.ecu_responds:
                return "Brak potwierdzenia komunikacji z ECU: " + probe[3]
            stored = self.execute("03")
            pending = self.execute("07")
            snapshot = ""
            if stored[3].startswith("Kody DTC (") and (self.protocol or "").removeprefix("A") in ("3", "4", "5"):
                snapshot = "\nDane z chwili wystąpienia usterki:\n" + self.freeze_frame()
            return ("Silnik • standard OBD2\n"
                    + "Protokół: " + self.protocol_label() + "\n"
                    + "Zapisane: " + self.fault_details(stored[3]) + "\n"
                    + "Oczekujące: " + self.fault_details(pending[3]) + "\n"
                    + "Obecne: status Renault wymaga zweryfikowanej definicji ECU" + snapshot)

    def freeze_frame(self):
        def read(pid):
            command = "02" + pid + "00"
            response = self._query(command)
            lines = response_lines(command, response)
            frame = payload_bytes(lines[0]) if len(lines) == 1 else None
            prefix = bytes.fromhex("42" + pid + "00")
            return frame[len(prefix):] if frame and frame.startswith(prefix) else None

        supported = read("00")
        if supported is None or len(supported) != 4:
            return "Sterownik nie udostępnił listy zapisanych parametrów"
        pids = mask_pids(supported)
        if "02" not in pids:
            return "Sterownik nie zwrócił kodu usterki dla ramki 00"
        cause = read("02")
        if cause is None or len(cause) != 2 or not any(cause):
            return "Brak potwierdzonej migawki dla ramki 00"
        details = [decode_dtc("03", b"\x43" + cause, self.protocol)]
        for pid in ("04", "05", "0C", "0D"):
            if pid not in pids:
                continue
            command = "01" + pid
            payload = read(pid)
            value = numeric_value(command, payload) if payload is not None else None
            if value is not None:
                _, label, unit = COMMANDS[command]
                details.append(f"{label}: {value:g} {unit}")
        return "\n".join(details)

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

    def available_parameters(self, probe=None):
        with self.lock:
            if probe is None:
                probe = self.probe(protocol=False)
            if not self.ecu_responds:
                return ()
            supported = []
            row = probe
            for mask in MASKS:
                payload = mode01_payload(mask, row[2])
                if payload is None or len(payload) != 4:
                    break
                found = mask_pids(payload, int(mask[2:], 16))
                supported.extend("01" + pid for pid in found if int(pid, 16) % 32)
                next_base = int(mask[2:], 16) + 32
                if next_base > 255 or f"{next_base:02X}" not in found:
                    break
                row = self._execute(f"01{next_base:02X}")
            return tuple(supported)

    def sample(self, command):
        if command not in PARAMETERS and command != "ATRV":
            raise ValueError("Parametr nie ma zweryfikowanej skali")
        row = self.execute(command)
        if command == "ATRV":
            return float(row[3][:-1]) if re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]+)?V", row[3]) else None
        payload = mode01_payload(command, row[2])
        return numeric_value(command, payload) if payload is not None else None

    def scan_parameters(self, probe=None):
        with self.lock:
            if probe is None:
                probe = self.probe(protocol=False)
            if not self.ecu_responds:
                return "Brak potwierdzenia komunikacji z ECU: " + probe[3]
            result = ["Silnik • parametry OBD2"]
            for command in self.available_parameters(probe):
                row = self._execute(command)
                result.append(row[1] + ": " + row[3])
                if command in ("0106", "0107"):
                    raw = mode01_payload(command, row[2])
                    if raw is not None and len(raw) == 1:
                        result[-1] += f" [PID {command} • A=0x{raw[0]:02X}]"
            return "\n".join(result)

    def scan_identity(self, probe=None):
        with self.lock:
            if probe is None:
                probe = self.probe()
            if not self.ecu_responds:
                return "Brak potwierdzenia komunikacji z ECU: " + probe[3]
            result = ["Protokół: " + self.protocol_label(),
                      "Rodzina / program / VDIAG: nieustalone"]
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

    def scan_all(self):
        with self.lock:
            probe = self.probe()
            if not self.ecu_responds:
                return self.scan_faults(probe)
            return "\n\n".join((self.scan_faults(probe), self.scan_identity(probe),
                                self.scan_parameters(probe)))

    def export(self):
        lines = ["MAT OBD2 – odpowiedzi rzeczywistego adaptera (nie potwierdzają tożsamości ECU)"]
        for command, label, response, decoded in self.history:
            lines.extend((f"> {command} | {label}", response, decoded))
        return "\n".join(lines)
