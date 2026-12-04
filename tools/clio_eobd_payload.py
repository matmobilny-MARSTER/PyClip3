"""Decode a single recorded, header-free standard EOBD response offline.

No transport, requests, ECU writes or inference of manufacturer-specific DF codes.
The caller supplies an already recorded ELM capture with a final prompt.
"""
from tools.elm_capture import classify_capture

# PID: (expected data bytes, key, Polish label, unit, scale).
def word(d):
    return int.from_bytes(d, "big")

FIELDS = {
    0x04: (1, "engine_load", "Obciążenie obliczone silnika", "%", lambda d: d[0]*100/255),
    0x05: (1, "coolant_temperature", "Temperatura cieczy chłodzącej", "°C", lambda d: d[0]-40),
    0x06: (1, "fuel_trim_short", "Korekta krótkoterminowa B1", "%", lambda d: (d[0]-128)*100/128),
    0x07: (1, "fuel_trim_long", "Korekta długoterminowa B1", "%", lambda d: (d[0]-128)*100/128),
    0x0B: (1, "manifold_pressure", "Ciśnienie bezwzględne MAP", "kPa", lambda d: d[0]),
    0x0C: (2, "engine_speed", "Obroty silnika", "rpm", lambda d: word(d)/4),
    0x0D: (1, "vehicle_speed", "Prędkość pojazdu", "km/h", lambda d: d[0]),
    0x0E: (1, "timing_advance", "Kąt wyprzedzenia zapłonu", "°", lambda d: d[0]/2-64),
    0x0F: (1, "intake_air_temperature", "Temperatura dolotu", "°C", lambda d: d[0]-40),
    0x11: (1, "throttle_position", "Położenie przepustnicy", "%", lambda d: d[0]*100/255),
}
STATUS_FIELDS = {
    0x01: (4, "monitor_status", "Status monitorów EOBD"),
    0x03: (2, "fuel_system_status", "Status układu paliwowego"),
    0x13: (1, "oxygen_sensor_locations", "Rozmieszczenie sond lambda"),
    0x1C: (1, "obd_standard", "Identyfikator standardu OBD"),
}
OXYGEN = {0x14: ("lambda_upstream_voltage", "Sonda lambda B1S1"),
          0x15: ("lambda_downstream_voltage", "Sonda lambda B1S2")}
SUPPORTED = frozenset(FIELDS) | frozenset(STATUS_FIELDS) | frozenset(OXYGEN)

def decode_capture(capture):
    result = classify_capture(capture)
    def out(state, **extra):
        return {"state": state, "source": "recorded_payload_unverified_origin",
                "read_only": True, **extra}
    if result["status"] != "unverified_hex":
        return out("adapter_status", adapter_status=result["status"])
    if len(result["frames"]) != 1:
        return out("ambiguous")
    frame = bytes.fromhex(result["frames"][0])
    if len(frame) < 2 or frame[0] != 0x41:
        return out("unsupported_frame")
    pid, data = frame[1], frame[2:]
    if pid in FIELDS:
        size, key, label, unit, scale = FIELDS[pid]
        if len(data) != size:
            return out("invalid_length", pid=f"{pid:02X}")
        return out("decoded", pid=f"{pid:02X}",
                   values=[dict(key=key, label=label, unit=unit, value=scale(data))])
    if pid in OXYGEN:
        if len(data) != 2:
            return out("invalid_length", pid=f"{pid:02X}")
        key, label = OXYGEN[pid]
        values = [dict(key=key, label=label, unit="V", value=data[0]/200)]
        if data[1] != 255:
            values.append(dict(key=key+"_trim", label=label+" – korekta", unit="%", value=(data[1]-128)*100/128))
        return out("decoded", pid=f"{pid:02X}", values=values,
                   trim_available=data[1] != 255)
    if pid in STATUS_FIELDS:
        size, key, label = STATUS_FIELDS[pid]
        if len(data) != size:
            return out("invalid_length", pid=f"{pid:02X}")
        return out("raw_status", pid=f"{pid:02X}", key=key, label=label, raw=data.hex().upper())
    return out("unsupported_pid", pid=f"{pid:02X}")

def describe_pid(capture):
    result = decode_capture(capture)
    state = result["state"]
    if state == "decoded":
        lines = [f"PID {result['pid']} • standard EOBD"]
        lines += [f"{v['label']}: {v['value']:.2f} {v['unit']}" for v in result["values"]]
        if result.get("trim_available") is False:
            lines.append("Korekta sondy: niedostępna")
    elif state == "raw_status":
        lines = [f"PID {result['pid']} • {result['label']}: {result['raw']}",
                 "Surowy status, bez interpretacji bitów."]
    else:
        labels = {"adapter_status": "Brak pojedynczej odpowiedzi danych",
                  "ambiguous": "Kilka ramek – niejednoznaczne źródło",
                  "unsupported_frame": "Nieobsługiwany format odpowiedzi",
                  "invalid_length": "Nieprawidłowa długość danych",
                  "unsupported_pid": "PID poza zakresem katalogu X65"}
        lines = [labels[state]]
    return "\n".join(lines + ["Odczyt zapisu offline; pochodzenie i aktualność danych niepotwierdzone."])
