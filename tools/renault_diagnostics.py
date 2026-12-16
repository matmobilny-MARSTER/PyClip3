"""Addressed, read-only ISO 14230 diagnostics for Clio II X65."""
from contextlib import contextmanager
from time import monotonic
import re
import sqlite3
from tools.x65_catalogue import bilingual
from tools.uch_comfort import UCH_DIGEST, eligible

SRS_REFERENCE = "80b9b465982a50bee4af13d648a031ca3dab6b348e47f25f429ea03eb17ab49f"
SRS_PL = {
    "9012": "Obwód klamry pasa kierowcy",
    "900B": "Boczna poduszka tułowia kierowcy",
    "9031": "Czujnik położenia fotela kierowcy",
    "9042": "Zasilanie sterownika",
    "900C": "Boczna poduszka tułowia pasażera",
    "9050": "Sieć CAN",
    "9008": "Czołowa poduszka kierowcy • stopień 2",
    "9007": "Czołowa poduszka kierowcy • standardowa lub stopień 1",
}
UCH_READS = ("21D0", "2194", "2182", "21DC", "21DD", "21A3", "21B1", "21D1", "21DA")


from tools.clio_live_identity import MODULE_LABELS, decode_identity
from tools.clio_uch_inventory import CATALOG as UCH_FEATURES
from tools.elm_console import ADAPTER_ERRORS, VLINKER_MC, payload_bytes, response_lines

# X65 K-line destinations. The optional module is reported only if it answers.
MODULES = {
    "engine": "7A", "abs": "01", "uch": "26", "airbag": "2C",
    "eps": "04", "instrument_cluster": "51", "hvac": "29",
}
# K-line session requests confirmed by CLIP's X65 topology and ECU metadata.
SESSIONS = {"7A": "10C0", "04": "10A0"}
UCH_FIELDS = {
    "Balayage Supp. apres lavage": "extra_wipe",
    "Variation cadencement par vitesse": "speed_wipers",
    "Presence Capteur Lumiere": "light_sensor",
    "CAR Client activé": "auto_lock",
    "Autorisation condamnation en roulant": "auto_lock",
    "Autorisation recondamnation automatique": "auto_relock",
    "Plafonnier temporisé": "courtesy_light",
    "Cadencement variable autorisé": "variable_wipers",
    "Presence Capteur Pluie": "rain_sensor",
    "Présence Running Lights": "daytime_lights",
    "Lave-projecteurs": "headlamp_washers",
}
UCH_CONFIG = "21D0"
UCH_PROFILE = "UCH___X65_Phase_2_Soft4.1a5.2"
SESSION_REJECTED = {0x11, 0x12, 0x31}
NRC = {0x11: "Usługa nieobsługiwana", 0x12: "Żądanie nieobsługiwane",
       0x21: "Sterownik zajęty", 0x22: "Niespełnione warunki odczytu",
       0x31: "Żądanie poza zakresem", 0x33: "Brak dostępu",
       0x78: "Sterownik nadal przetwarza żądanie"}


class RenaultResponseError(ValueError):
    def __init__(self, message, nrc=None):
        super().__init__(message)
        self.nrc = nrc


def kwp_payload(frame, address):
    """Validate a physically addressed ISO 14230 frame shown by ELM ATH1."""
    if len(frame) < 5 or frame[0] & 0xC0 != 0x80:
        raise RenaultResponseError("Brak fizycznego nagłówka KWP")
    if frame[1:3] != bytes((0xF1, int(address, 16))):
        raise RenaultResponseError("Odpowiedź KWP pochodzi z innego adresu")
    length = frame[0] & 0x3F
    start = 3
    if not length:
        length = frame[3]
        start += 1
    if not length or len(frame) != start + length + 1:
        raise RenaultResponseError("Nieprawidłowa długość ramki KWP")
    if sum(frame[:-1]) & 0xFF != frame[-1]:
        raise RenaultResponseError("Błędna suma kontrolna KWP")
    return frame[start:-1]


def positive_response(command, response, prefix, address=None):
    lines = response_lines(command, response)
    if not lines or [line.upper() for line in lines] == ["NO DATA"]:
        raise RenaultResponseError("Brak odpowiedzi ECU")
    match = None
    accepted = []
    for line in lines:
        if line.upper() in ADAPTER_ERRORS:
            raise RenaultResponseError("Status adaptera: " + line)
        frame = payload_bytes(line)
        if not frame:
            raise RenaultResponseError("Niekompletna odpowiedź ECU")
        if address is not None:
            frame = kwp_payload(frame, address)
        if frame.startswith(bytes((0x7F, int(command[:2], 16)))) and len(frame) == 3:
            match = frame[2]
            if match == 0x78 and not accepted:
                continue
            raise RenaultResponseError(f"{NRC.get(match, 'Odpowiedź negatywna')} (NRC {match:02X})", match)
        if not frame.startswith(prefix):
            raise RenaultResponseError("Odpowiedź nie pasuje do żądania")
        accepted.append(frame)
    if len(accepted) == 1:
        return accepted[0]
    if match == 0x78 and not accepted:
        raise RenaultResponseError(NRC[match] + " (NRC 78)", match)
    raise RenaultResponseError("Niejednoznaczna odpowiedź ECU")


def ddt_identity(payload):
    if len(payload) < 20 or not payload.startswith(b"\x61\x80"):
        return None
    try:
        supplier = payload[8:11].decode("ascii").strip(" \0").upper()
    except UnicodeError:
        return None
    if not re.fullmatch(r"[A-Z0-9]{1,3}", supplier):
        return None
    return {"DiagVersion": str(payload[7]), "Supplier": supplier,
            "Soft": payload[16:18].hex().upper(), "Version": payload[18:20].hex().upper()}


def uch_feature_rows(values=(), failure=None):
    """Report only configuration flags with a defined boolean label."""
    observed = {}
    for value in values:
        key = UCH_FIELDS.get(value["name"])
        if key and isinstance(value["value"], str):
            option = value["value"].strip().casefold()
            if option in ("oui", "non"):
                observed.setdefault(key, []).append(option == "oui")
    rows = []
    for feature, (label, _) in UCH_FEATURES.items():
        flags = observed.get(feature, [])
        state = "Niezweryfikowana"
        if False in flags:
            state = "Nieaktywna"
        elif flags and (feature != "auto_lock" or len(flags) == 2):
            state = "Aktywna"
        elif failure and feature in UCH_FIELDS.values():
            state = failure
        rows.append({"name": label, "state": state})
    return rows


def read_description(plan):
    command, name = plan
    # Leave identification data and key/immobilizer records out of bulk reads.
    sensitive = ("vin", "apv", "antid", "immob", "key", "serial", "sagem test", "antidém", "clé", "secret", "password", "eeprom")
    return command not in ("2180", "2181", "22F190") and not any(
        item in name.casefold() for item in sensitive)


class RenaultDiagnostics:
    def __init__(self, console, index):
        self.console = console
        self.index = index
        self.frames = []
        self.connection_id = None
        self.fast_responses = {}
        self.short_timeout = False

    def request(self, command, address, prefix):
        expected = bytes.fromhex(prefix)
        read = command.startswith(("21", "22")) or command == "17FF00"
        for attempt in range(2 if read else 1):
            response = self.console._query(command, address)
            self.frames.append({"address": address, "request": command, "response": response})
            try:
                return positive_response(command, response, expected, address)
            except RenaultResponseError as exc:
                if exc.nrc != 0x21 or not read or attempt:
                    raise

    def configure(self, command, expected=("OK",), address=None):
        response = self.console._query(command)
        if address is not None:
            self.frames.append({"address": address, "request": command, "response": response})
        lines = [line.upper() for line in response_lines(command, response)]
        if command in ("ATFI", "ATSI") and not lines:
            lines = [line.strip().upper() for line in response.replace("\r", "\n").split("\n")
                     if line.strip().upper() == "BUS INIT: OK"]
        if len(lines) != 1 or lines[0] not in expected:
            detail = " ".join(lines)[:100] or "brak odpowiedzi"
            raise RenaultResponseError(f"Adapter odrzucił {command} ({detail})")

    @contextmanager
    def transport_session(self):
        with self.console.lock:
            self.frames = []
            if not self.console.transport:
                raise ValueError("Brak połączenia z adapterem")
            try:
                if self.console.connection_id != self.connection_id:
                    self.fast_responses.clear()
                    self.connection_id = self.console.connection_id
                yield
            except Exception:
                try:
                    self.console.restore_obd()
                except Exception:
                    pass
                raise
            else:
                self.console.restore_obd()

    def start_iso(self, address, fast):
        self.short_timeout = False
        self.configure("ATPC")
        for cmd in ("ATSP5" if fast else "ATSP4", "ATSH81" + address + "F1",
                    "ATH1", "ATIB10", "ATSTFA", "ATAT0"):
            self.configure(cmd)
        if not fast:
            self.configure("ATIIA" + address)
        try:
            self.configure("ATFI" if fast else "ATSI", ("OK", "BUS INIT: OK"), address)
        except RenaultResponseError as init_error:
            if not fast or address != "7A":
                raise
            # Let the first addressed read trigger automatic fast initialization.
            # Do not assume that ATFI failed because the ECU was absent.
            try:
                payload = self.request("2180", address, "6180")
                if len(payload) != 26:
                    raise RenaultResponseError("Niepełna identyfikacja silnika")
                return payload
            except RenaultResponseError as read_error:
                raise RenaultResponseError(f"{init_error} • automatyczny start 2180: {read_error}") from read_error
        try:
            self.request("81", address, "C1")
        except RenaultResponseError:
            # ELM may already have opened the bus during FI/SI.
            pass
        session = SESSIONS.get(address)
        if session:
            try:
                self.request(session, address, "50" + session[2:])
            except RenaultResponseError as exc:
                if exc.nrc is not None and exc.nrc not in SESSION_REJECTED:
                    raise
                # A complete identification can also arrive in the default session.
        return self.request("2180", address, "6180")

    def connect_ecu(self, address):
        try:
            return self.start_iso(address, fast=True)
        except RenaultResponseError as fast:
            try:
                return self.start_iso(address, fast=False)
            except RenaultResponseError as slow:
                raise RenaultResponseError(f"Fast Init: {fast} • Slow Init: {slow}", slow.nrc) from slow

    def read_parameter(self, command, address, reply):
        if (not self.short_timeout and self.console.profile == VLINKER_MC
                and self.fast_responses.get(address, 0) >= 3):
            try:
                self.configure("ATSTC8")
                self.short_timeout = True
            except RenaultResponseError:
                self.fast_responses.pop(address, None)
        start = monotonic()
        try:
            result = self.request(command, address, reply)
        except RenaultResponseError as error:
            self.fast_responses.pop(address, None)
            if not self.short_timeout or str(error) != "Brak odpowiedzi ECU":
                raise
            self.configure("ATSTFA")
            self.short_timeout = False
            return self.request(command, address, reply)
        if monotonic() - start < 0.45:
            self.fast_responses[address] = min(3, self.fast_responses.get(address, 0) + 1)
        else:
            self.fast_responses.pop(address, None)
        return result

    def read_module(self, module, address, mode, selection=None, expected_profile=None):
        row = {"module": module, "address": address, "status": "", "values": [], "errors": []}
        try:
            payload = self.connect_ecu(address)
        except RenaultResponseError as exc:
            row["status"] = str(exc)
            return row
        row["identity"] = ddt_identity(payload)
        row["clip"] = decode_identity(address, payload.hex())
        row["status"] = "Odpowiedź 6180"
        matches = self.index.candidates(row["identity"], address) if self.index.path.exists() else []
        if expected_profile is not None and matches != [expected_profile]:
            row["status"] += " • zmieniła się identyfikacja wariantu DDT"
            return row
        known = bool(row["clip"] and row["clip"]["matched"])
        candidate = (not matches and address == "26" and known
                     and payload[8:11] == b"\x0021" and payload[16:20].hex() == "00040007"
                     and self.index.path.exists()
                     and dict(self.index.profiles()).get(UCH_DIGEST) == UCH_PROFILE)
        if candidate:
            row["candidate"] = UCH_DIGEST
            row["status"] += " • UCH Phase 2 • inny dostawca, odczyty orientacyjne, zapis zablokowany"
        elif len(matches) != 1:
            row["status"] += f" • wariant DDT nieustalony ({len(matches)} dopasowań)"
            if not self.index.path.exists():
                row["status"] += " • zaimportuj indeks X65 w Bazie DDT/CLIP"
            if mode == "full" and known and address == "04":
                try:
                    raw = self.read_parameter("21C2", address, "61C2")
                    row["status"] += " • 21C2 " + raw.hex(" ").upper() + " (układ niepotwierdzony)"
                except RenaultResponseError as exc:
                    row["errors"].append(f"21C2 • {exc}")
            if mode in ("full", "faults"):
                self.read_faults(row, None)
                if (known and address == "2C" and self.index.path.exists()
                        and payload[8:11] == b"037" and payload[16:20].hex() == "05000002"):
                    for fault in row.get("faults", ()):
                        labels = self.index.fault_labels(SRS_REFERENCE, str(int(fault["hex"], 16)))
                        fault["suggestions"] = [SRS_PL.get(fault["hex"], name)
                                                for domain, name in labels if domain == "DDT"]
            return row
        profile = UCH_DIGEST if candidate else matches[0]
        if not candidate:
            row["profile"] = profile
            row["label"] = dict(self.index.profiles()).get(profile, profile)
        plans = dict(filter(read_description, self.index.read_plans(profile)))
        if profile == UCH_DIGEST:
            plans = {cmd: plans[cmd] for cmd in UCH_READS if cmd in plans}
        if not candidate:
            row["plans"] = plans
        if mode == "uch":
            commands = (UCH_CONFIG,) if (candidate or row["label"] == UCH_PROFILE) and UCH_CONFIG in plans else ()
        elif mode == "full":
            commands = tuple(plans)
        elif mode == "faults" and profile == UCH_DIGEST:
            commands = tuple(cmd for cmd in ("2194", "2182") if cmd in plans)
        elif selection in plans:
            commands = (selection,)
        else:
            commands = ()
        row["requested"] = len(commands)
        row["decoded"] = 0
        for command in commands:
            reply = ("61" if command.startswith("21") else "62") + command[2:]
            try:
                data = self.read_parameter(command, address, reply)
                values = self.index.decode(profile, command, data.hex(), include_options=mode == "uch")
                row["values"].extend(dict(value, command=command) for value in values)
                row["decoded"] += 1
                if (mode == "uch" and profile == UCH_DIGEST and not candidate
                        and eligible(payload) and len(data) == 5):
                    row.update(config_hex=data.hex(), ecu_hex=payload.hex(), link=self.console.connection_id)
            except RenaultResponseError as exc:
                row["errors"].append(f"{command} • {exc}")
                if mode == "uch":
                    row["uch_error"] = ("Nieobsługiwana" if exc.nrc in SESSION_REJECTED
                                        else "Błąd odczytu")
            except (ValueError, sqlite3.Error) as exc:
                row["errors"].append(f"{command} • {exc}")
                if mode == "uch":
                    row["uch_error"] = "Błąd odczytu"
        if mode in ("full", "faults"):
            if profile == UCH_DIGEST and known:
                row["status"] += " • flagi 2194/2182 (odczyt oddzielny od DTC 17FF00)"
            else:
                self.read_faults(row, profile)
        return row

    def read_faults(self, row, profile):
        if not row["clip"] or not row["clip"]["matched"]:
            row["errors"].append("DTC nieodczytane • niepotwierdzony wariant CLIP")
            return
        try:
            reply = self.request("17FF00", row["address"], "57")
            row["faults"] = self.decode_faults(profile, reply)
        except RenaultResponseError as exc:
            if exc.nrc == 0x11:
                row["errors"].append("DTC nieodczytane • sterownik nie obsługuje 17FF00 (NRC 11)")
            else:
                row["errors"].append("DTC nieodczytane • 17FF00 • " + str(exc))
        except ValueError as exc:
            row["errors"].append("17FF00 • " + str(exc))

    def decode_faults(self, profile, payload):
        if len(payload) < 2 or payload[0] != 0x57 or len(payload) != 2 + payload[1] * 3:
            raise RenaultResponseError("Niepełna ramka usterek Renault")
        rows = []
        for offset in range(2, len(payload), 3):
            code = int.from_bytes(payload[offset:offset + 2], "big")
            status = payload[offset + 2]
            labels = self.index.fault_labels(profile, str(code)) if profile else []
            rows.append({"hex": f"{code:04X}", "status": f"{status:02X}", "labels": labels})
        return rows

    def scan(self, mode="identity", progress=lambda message: None, target=None, command=None,
             expected_profile=None):
        modules = {"uch": MODULES["uch"]} if mode == "uch" else MODULES
        if target is not None:
            modules = {target: MODULES[target]}
        rows = []
        with self.transport_session():
            for i, (module, address) in enumerate(modules.items(), 1):
                progress(f"{i}/{len(modules)} • {MODULE_LABELS[module]}")
                rows.append(self.read_module(module, address, mode, command, expected_profile))
        return rows


def summary(rows):
    blocks = []
    for row in rows:
        lines = [MODULE_LABELS[row["module"]] + " • KWP " + row["address"], row["status"]]
        identity = row.get("clip")
        if identity:
            lines.append(f"Numer części {identity['part']} • VDIAG {identity['vdiag']}")
            if identity["program"]:
                lines.append("Program " + identity["program"])
            if identity["matched"]:
                lines.append("Identyfikacja CLIP " + identity["profile_id"])
        if row.get("identity"):
            lines.append("DDT • " + " • ".join(f"{k}={v}" for k, v in row["identity"].items()))
        if row.get("label"):
            lines.append("Wariant DDT " + row["label"])
        if row.get("requested"):
            lines.append(f"Odczytane grupy {row['decoded']}/{row['requested']} • pola {len(row['values'])}")
        group = None
        for value in row["values"]:
            if value.get("command") != group:
                group = value.get("command")
                lines.append(f"[{group}]" + (" • interpretacja orientacyjna" if row.get("candidate") else ""))
            state = "Stan nieopisany" if value["value"] is None else str(value["value"])
            lines.append(bilingual(value["name"]) + " • " + state + (" " + value["unit"] if value["unit"] else ""))
            if value.get("options"):
                lines.append("  Wartości: " + ", ".join(f"{key} = {label}"
                                                       for key, label in value["options"].items()))
        faults = row.get("faults", ())
        if faults:
            unique = len({fault["hex"] for fault in faults})
            lines.append(f"Rekordy DTC: {len(faults)} • różne kody: {unique}")
            lines.append("Status HEX • aktywność usterek nieustalona")
        counts = {}
        for fault in faults:
            key = fault["hex"], fault["status"]
            counts[key] = counts.get(key, 0) + 1
        for fault in faults:
            count = counts.pop((fault["hex"], fault["status"]), 0)
            if not count:
                continue
            label = " / ".join(name for _, name in fault["labels"])
            if fault.get("suggestions"):
                label = "AB82E • inna wersja, orientacyjnie: " + " / ".join(fault["suggestions"])
            if count > 1:
                label = f"×{count} {label}"
            lines.append(f"DTC {fault['hex']} • status {fault['status']} {label}".rstrip())
        if row.get("faults") == []:
            lines.append("Brak usterek w odpowiedzi 57")
        blocks.append("\n".join(lines + row["errors"]))
    return "\n\n".join(blocks)
