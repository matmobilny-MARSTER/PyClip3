"""In-process synthetic ECU adapter for the offline MAT OBD2 preview."""
from tools.virtual_ecu.elm_sim import ElmSession, PROFILES
from tools.virtual_ecu.replay import validate_sample

SCENARIOS = ("idle", "driving", "fault", "no-data", "bus-error")
PARAMETERS = {
    "010C": ("engine_speed", "rpm", lambda b: int.from_bytes(b[2:], "big") / 4),
    "010D": ("vehicle_speed", "km/h", lambda b: b[2]),
    "0105": ("coolant_temperature", "°C", lambda b: b[2] - 40),
}
ECU = "SIM-ENGINE"

def _read(session, cmd):
    reply = session.reply(cmd).decode("ascii")
    if not reply.endswith("\r>") or reply.count(">") != 1:
        raise ValueError("invalid simulated framing")
    result = validate_sample(cmd, reply[:-2])
    if result in ("NO DATA", "BUS ERROR"):
        return None, result
    return bytes.fromhex(result), None

def _faults(payload):
    codes = set()
    for i in range(1, len(payload), 2):
        a, b = payload[i:i+2]
        if a or b:
            codes.add("PCBU"[a >> 6] + str((a >> 4) & 3) + f"{a & 15:X}{b:02X}")
    return [{"code": c, "status": "stored"} for c in sorted(codes)]

def make_virtual_session(scenario):
    if scenario not in SCENARIOS:
        raise ValueError("unknown synthetic scenario")
    session = ElmSession(scenario)
    if session.reply("ATE0") != b"ATE0\rOK\r>":
        raise ValueError("invalid synthetic handshake")
    samples, errors = [], []
    for cmd, (key, unit, decode) in PARAMETERS.items():
        payload, error = _read(session, cmd)
        if error:
            errors.append(error)
            continue
        samples.append({"key": key, "unit": unit, "value": decode(payload),
                        "t_s": 0, "quality": "valid", "source": "synthetic_virtual_ecu",
                        "ecu_id": ECU})
    payload, error = _read(session, "03")
    if error:
        errors.append(error)
    faults = _faults(payload) if payload is not None else []
    state = "complete" if not errors else ("partial" if samples or payload is not None else "no_response")
    return {"schema_version": 1, "synthetic": True,
            "fault_inventory": {"schema_version": 1, "vehicle_id": "DEMO-SYNTHETIC",
                                "modules": [{"module_id":"engine","ecu_id":ECU,
                                             "scan_state":state,"faults":faults}]},
            "samples": samples}
