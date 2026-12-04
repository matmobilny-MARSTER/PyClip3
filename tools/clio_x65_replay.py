"""Synthetic X65 identity replay and catalog summary. No device I/O."""
from tools.clio_live_identity import PROFILE, decode_identity

LABELS = {
    "engine": ("Silnik", "5NR", "Silny kandydat: program 25 / wersja 7507; dostawca niepotwierdzony."),
    "abs": ("ABS", "Bosch ABS8", "Kandydat na podstawie Vdiag; pełna identyfikacja niepotwierdzona."),
    "uch": ("UCH", "X65 Phase 2 / Transv 7.1", "Kandydaci; pełna identyfikacja niepotwierdzona."),
    "airbag": ("AIRBAG", "AB82E X65 Phase 2", "Kandydat na podstawie Vdiag; pełna identyfikacja niepotwierdzona."),
    "eps": ("EPS", "DAE X65 V2.6", "Jedynie odpowiedź w skanie; pełna identyfikacja niepotwierdzona."),
}
SCENARIOS = ("nominal", "timeout", "wrong_version", "truncated", "wrong_program", "unknown_address")

def catalog_text():
    lines = ["KATALOG X65 • metadane offline", "CLIP 149 / DDT2000: kandydaci, nie kwalifikacja sesji.", ""]
    for address, (module, eid, _, _, version, evidence) in PROFILE.items():
        name, family, note = LABELS[module]
        lines.extend([f"{name} • ID {eid} • Vdiag {version}", family, note, ""])
    lines.append("Brak zweryfikowanego dekodowania DF 25/04. Żadna definicja nie jest aktywowana.")
    return "\n".join(lines)

def replay(scenario="nominal"):
    """Build synthetic responses in memory and classify using the existing parser."""
    if scenario not in SCENARIOS:
        raise ValueError("Unknown synthetic scenario")
    rows = []
    for address, (module, _, _, part, version, _) in PROFILE.items():
        data = bytearray(bytes.fromhex("6180" + part + version) + bytes(17))
        if module == "engine":
            data[17] = 0x25
        if scenario == "timeout" and module == "abs":
            raw = None
        else:
            if scenario == "wrong_version" and module == "uch":
                data[7] ^= 1
            if scenario == "wrong_program" and module == "engine":
                data[17] = 0x24
            if scenario == "truncated" and module == "airbag":
                data = data[:3]
            raw = data.hex()
        addr = "FF" if scenario == "unknown_address" and module == "eps" else address
        decoded = decode_identity(addr, raw) if raw is not None else None
        state = ("no_response" if raw is None else "invalid_response" if decoded is None
                 else "matched_fixture" if decoded["matched"] else "mismatch")
        rows.append({"module": module, "state": state, "synthetic": True,
                     "activation_allowed": False, "fault_catalog_verified": False})
    return {"synthetic": True, "scenario": scenario, "rows": rows,
            "activation_allowed": False, "vehicle_connected": False}

def replay_text(scenario="nominal"):
    report = replay(scenario)
    states = {"no_response": "Brak odpowiedzi", "invalid_response": "Niepoprawna odpowiedź",
              "matched_fixture": "Zgodność ze wzorcem testowym", "mismatch": "Niezgodność"}
    return "\n".join(["SYMULACJA • dane fikcyjne", "Scenariusz: " + scenario, ""] +
                     [LABELS[row["module"]][0] + ": " + states[row["state"]] for row in report["rows"]] +
                     ["", "Nie jest to wynik diagnostyki pojazdu."])
