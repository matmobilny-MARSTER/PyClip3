"""Stage 08: synthetic application events only. No transport or ECU requests."""
from tools.clio_storage import decode_session
from tools.clio_ddt_scale import scale_integer

MODULES = ("Injection", "ABS", "UCH", "Airbag", "EPS")
FAULTS = ("timeout", "disconnected", "malformed", "identity_mismatch")
MAX_EVENTS = 512
MAX_SIGNALS = 256

# Invented test fixtures, not a manufacturer's catalog.
FIXTURE = {"version": 3, "signals": [
    {"id": "Injection:DEMO_COUNTER", "module": "Injection", "bit_count": 16,
     "width_explicit": True, "field_binding": "single", "signed": False,
     "status": "offline_candidate", "step": "0.5", "offset": "0", "divisor": "1", "unit": "demo"},
    {"id": "ABS:DEMO_COUNTER", "module": "ABS", "bit_count": 8,
     "width_explicit": False, "field_binding": "single", "signed": False,
     "status": "offline_candidate", "step": "2", "offset": "0", "divisor": "1", "unit": "demo"},
]}


def catalog_signals(catalog):
    if (not isinstance(catalog, dict) or type(catalog.get("version")) is not int
            or catalog["version"] != 3 or not isinstance(catalog.get("signals"), list)
            or not 1 <= len(catalog["signals"]) <= MAX_SIGNALS):
        raise ValueError("Invalid catalog")
    signals = {}
    for item in catalog["signals"]:
        if not isinstance(item, dict):
            raise ValueError("Invalid signal")
        key, module = item.get("id"), item.get("module")
        if (not isinstance(key, str) or not 1 <= len(key) <= 128
                or module not in MODULES or not key.startswith(module + ":")
                or key in signals or any(ord(c) < 32 for c in key)):
            raise ValueError("Invalid or duplicate signal")
        signals[key] = dict(item)
    return signals


def load_catalog(text):
    return catalog_signals(decode_session(text))


def replay(signals, scenario):
    """Strict synthetic replay; uncertainty never upgrades to a qualified reading."""
    if (not isinstance(scenario, dict) or set(scenario) != {"synthetic", "events"}
            or scenario["synthetic"] is not True or not isinstance(scenario["events"], list)
            or len(scenario["events"]) > MAX_EVENTS):
        raise ValueError("Synthetic scenario required")
    result = []
    for index, event in enumerate(scenario["events"]):
        out = {"index": index, "synthetic": True, "qualified": False,
               "value": None, "status": "malformed"}
        result.append(out)
        if not isinstance(event, dict) or event.get("module") not in MODULES:
            continue
        module = event["module"]
        out["module"] = module
        kind = event.get("kind")
        if kind == "identify" and set(event) == {"module", "kind"}:
            out.update(status="synthetic_identity", identity="SIM-" + module)
            continue
        if kind == "fault" and set(event) == {"module", "kind", "fault"} and event["fault"] in FAULTS:
            out["status"] = event["fault"]
            continue
        if (kind != "sample" or set(event) != {"module", "kind", "signal", "raw"}
                or not isinstance(event["signal"], str)):
            continue
        key = event["signal"]
        out["signal"] = key
        definition = signals.get(key)
        if definition is None:
            out["status"] = "unknown_signal"
            continue
        if definition["module"] != module:
            out["status"] = "module_mismatch"
            continue
        if definition.get("status") != "offline_candidate" or definition.get("signed") is not False:
            out["status"] = "blocked_definition"
            continue
        width, raw = definition.get("bit_count"), event["raw"]
        if type(width) is not int or not 1 <= width <= 64 or type(raw) is not int or not 0 <= raw < 2**width:
            out["status"] = "invalid_scalar"
            continue
        if definition.get("width_explicit") is not True or definition.get("field_binding") != "single":
            out["status"] = "unqualified_definition"
            continue
        try:
            attrs = {name: definition[key] for name, key in
                     (("Step", "step"), ("Offset", "offset"), ("DivideBy", "divisor"))}
            attrs["Unit"] = definition.get("unit")
            # Preserve the conservative stage 07 scaling restriction.
            from tools.clio_ddt_scale import scale_definition
            _, offset, divisor, _ = scale_definition(attrs)
            if offset != 0 and divisor != 1:
                raise ValueError("Ambiguous scaling")
            value = scale_integer(raw, attrs)
        except (ValueError, KeyError, TypeError, ArithmeticError):
            out["status"] = "blocked_definition"
            continue
        out.update(status="synthetic_scalar", value=value["value"], unit=value["unit"])
    return result


def demo_scenario(signals, with_faults=False):
    events = [{"module": module, "kind": "identify"} for module in MODULES]
    events += [{"module": d["module"], "kind": "sample", "signal": key, "raw": 1}
               for key, d in sorted(signals.items())]
    if with_faults:
        events.extend({"module": module, "kind": "fault", "fault": fault}
                      for module, fault in zip(MODULES, FAULTS))
    return {"synthetic": True, "events": events}


def demo_text(text="", with_faults=False):
    signals = load_catalog(text) if text.strip() else catalog_signals(FIXTURE)
    rows = replay(signals, demo_scenario(signals, with_faults))
    lines = ["SYMULACJA — dane fikcyjne, nigdy odczyt pojazdu",
             "Katalog lokalny v3 (niezweryfikowany)" if text.strip() else "Katalog fikcyjny testowy",
             "Każdy wynik: synthetic=true, qualified=false.", ""]
    names = {"synthetic_identity": "Tożsamość fikcyjna", "synthetic_scalar": "Próbka fikcyjna",
             "unqualified_definition": "Brak kwalifikacji definicji", "blocked_definition": "Definicja zablokowana",
             "timeout": "Brak odpowiedzi", "disconnected": "Utrata połączenia",
             "malformed": "Błędne dane", "identity_mismatch": "Niezgodna identyfikacja",
             "unknown_signal": "Nieznany sygnał", "module_mismatch": "Niezgodny moduł",
             "invalid_scalar": "Niepoprawna liczba"}
    for row in rows:
        label = names[row["status"]]
        key = row.get("signal", row.get("identity", row.get("module", "?")))
        value = row["value"]
        suffix = "" if value is None else " = " + value + " " + (row.get("unit") or "")
        lines.append(key + " — " + label + suffix)
    return "\n".join(lines)
