"""Offline identification for Clio II X65 using observed ECU signatures.

No vehicle connection, writes, actuator operations or pickle loading.
Part numbers are packed decimal; version bytes remain hexadecimal.
"""
import argparse
import json
import re
from pathlib import Path
import zipfile
import io
import xml.etree.ElementTree as ET

PROFILE = {
    "7A": ("engine", "37", "NJE_X65PH2_0025_04_A", "8200262885", "04", "confirmed_scan"),
    "01": ("abs", "239", "ABS_800665_0665_18_A", "7701055398", "18", "confirmed_scan"),
    "26": ("uch", "5002", "ANT_UCHX65_0304_04_A", "8200234045", "04", "confirmed_scan"),
    "2C": ("airbag", "1618", "ABG_X65Ph2_0802_10_A", "8200375763", "10", "confirmed_scan"),
    "04": ("eps", "508", "DAV_DAEX65_0106_04_A", "8200061924", "04", "response_only"),
}
MAX_ARCHIVE = 100 * 1024 * 1024
MAX_XML = 20 * 1024 * 1024
MAX_LOG = 4 * 1024 * 1024

def decode_identity(address, response):
    """Classify a recorded response, not a live diagnostic request."""
    address = str(address).upper()
    if address not in PROFILE:
        return None
    if not isinstance(response, str) or len(response) > 1024:
        return None
    try:
        data = bytes.fromhex(response)
    except ValueError:
        return None
    if len(data) != 26 or data[:2] != bytes.fromhex("6180"):
        return None
    part = data[2:7].hex().upper()
    if not part.isdecimal():
        return None
    vdiag = f"{data[7]:02X}"
    module, ecu_id, doc, expected, version, status = PROFILE[address]
    matched = part == expected and vdiag == version
    # The engine definition also matches byte rank 16 (relative to 61 80).
    program = f"{data[17]:02X}" if module == "engine" else None
    if module == "engine":
        matched = matched and program == "25"
    result = {"module": module, "address": address, "part": part,
              "vdiag": vdiag, "program": program,
              "matched": matched, "profile_id": ecu_id if matched else None,
              "definition": doc if matched else None,
              "evidence": status if matched else "unmatched_response",
              "read_only": True, "fault_catalog_verified": False}
    return result

def audit_database(database):
    """Audit the user's own database in memory without copying its contents."""
    with zipfile.ZipFile(database) as z:
        info = z.getinfo("EcuRenault/Uces.xml")
        if info.file_size > MAX_XML:
            raise ValueError("Database XML exceeds limit")
        xml = z.read(info)
        # Standard library parser; do not permit DTD/entity declarations.
        if re.search(r"<!\s*(DOCTYPE|ENTITY)", xml.decode("utf-16" if xml.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"), re.I):
            raise ValueError("DTD or entity declaration is not allowed")
        root = ET.fromstring(xml)
        result = []
        for address, (module, eid, doc, _, _, _) in PROFILE.items():
            rows = [e for e in root.findall("EcuData")
                    if e.get("name") == eid and e.get("doc") == doc]
            model = (rows[0].findtext("ModelId") or "").strip() if len(rows) == 1 else ""
            optimizer = (rows[0].findtext("OptimizerId") or "").strip() if len(rows) == 1 else ""
            result.append({"module": module, "address": address,
                           "definition_matches": len(rows),
                           "model_id_present": bool(model),
                           "optimizer_id_present": bool(optimizer),
                           "state": "unresolved_definition" if len(rows) != 1 or not model or not optimizer else "references_present_unverified"})
        return result

def audit_log(log):
    """Match complete responses to the active address and preceding 2180 request."""
    if not isinstance(log, str) or len(log.encode("utf-8")) > MAX_LOG:
        raise ValueError("Log PyRen ma przekroczony limit rozmiaru")
    address = None
    waiting = False
    found = {}
    for line in log.splitlines():
        target = re.match(r"^#(?:connect to|check):\s+\d+ Addr:([0-9A-Fa-f]{2})\b", line)
        if target:
            address = target[1].upper()
            waiting = False
            continue
        request = re.match(r"^>\[[^]]+\](.*)$", line)
        if request:
            waiting = bool(address and request[1].strip().upper() == "2180")
            continue
        if not waiting:
            continue
        if line.strip().upper() in (">", "NO DATA", "TIMEOUT", "STOPPED") or re.match(r"^7F\s", line, re.I):
            waiting = False
            continue
        if re.match(r"^61\s+80(?:\s|$)", line, re.I):
            waiting = False
            row = decode_identity(address, line)
            if row:
                found[(address, row["part"], row["vdiag"], row["program"])] = row
    return list(found.values())


MODULE_LABELS = {"engine": "Silnik", "uch": "UCH", "abs": "ABS/ESP", "airbag": "SRS",
                 "eps": "Wspomaganie", "instrument_cluster": "Wskaźniki", "hvac": "Klimatyzacja"}


def recorded_profile():
    path = Path(__file__).resolve().parents[1] / "profiles" / "clio_ii_x65_observed.json"
    return json.loads(path.read_text(encoding="utf-8"))


def recorded_identity_text():
    profile = recorded_profile()
    engine = profile["engine"]
    lines = ["Wcześniejszy log PyRen • " + profile["evidence_date"],
             f"Silnik • numer części {engine['reference']} • program {engine['program_hex']}"
             f" • VDIAG {engine['vdiag_hex']}",
             "Kalibracja odnotowana w logu: " + engine["calibration_id"],
             "Kandydat rodziny: " + engine["family_candidate"]]
    return "\n".join(lines)


def recorded_modules_text():
    lines = ["Moduły we wcześniejszym logu PyRen • " + recorded_profile()["evidence_date"]]
    states = {"confirmed_scan": "odnotowana identyfikacja",
              "response_only": "odnotowana odpowiedź",
              "not_confirmed": "brak potwierdzenia w zapisie"}
    for row in recorded_profile()["modules"]:
        reference = f" • ID CLIP {row['definition_id']}" if "definition_id" in row else ""
        lines.append(f"{MODULE_LABELS[row['id']]} • {states[row['state']]}{reference}")
    return "\n".join(lines)


def imported_identity_text(rows):
    if not rows:
        return "Brak kompletnych odpowiedzi 6180 powiązanych z żądaniem i adresem w logu."
    lines = ["Identyfikacja z importowanego logu PyRen"]
    for row in rows:
        module = MODULE_LABELS[row["module"]]
        format = (f"{module} • adres {row['address']} • numer części {row['part']}"
                  f" • VDIAG {row['vdiag']}")
        if row["program"]:
            format += " • program " + row["program"]
        if row["matched"]:
            format += " • kandydat CLIP " + row["profile_id"]
        lines.append(format)
    return "\n".join(lines)


def audit_archive(path):
    with zipfile.ZipFile(path) as outer:
        db = outer.getinfo("pyren/pyrendata_232_and_Lada_and_OldRenault.zip")
        log = outer.getinfo("pyren/logs/elm_Clio")
        if db.file_size > MAX_ARCHIVE or log.file_size > MAX_LOG:
            raise ValueError("Archive entry exceeds limit")
        return {"schema_version": 1, "read_only": True,
                "definitions": audit_database(io.BytesIO(outer.read(db))),
                "identities": audit_log(outer.read(log).decode("utf-8", errors="replace")),
                "note": "Identification is not a DTC read; configuration and fault status are unknown."}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    args = parser.parse_args()
    print(json.dumps(audit_archive(args.archive), ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
