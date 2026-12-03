"""Compare two recorded diagnostic inventories offline; no ECU communication."""
import json
import argparse
import re

CODE = re.compile(r"(?:[PBCU][0-9A-F]{4}|DF[0-9]{3,4})", re.ASCII)
STATUSES = frozenset(("present", "stored", "pending", "unknown"))
SCAN_STATES = frozenset(("complete", "partial", "no_response", "unsupported"))

def inventory(report):
    if not isinstance(report, dict) or report.get("schema_version") != 1:
        raise ValueError("Unsupported report schema")
    vehicle = report.get("vehicle_id")
    if not isinstance(vehicle, str) or not vehicle.strip():
        raise ValueError("Missing local vehicle identifier")
    modules = report.get("modules")
    if not isinstance(modules, list):
        raise ValueError("Missing module list")
    result = {}
    for module in modules:
        if not isinstance(module, dict):
            raise ValueError("Invalid module")
        key = tuple(module.get(k) for k in ("module_id", "ecu_id"))
        if not all(isinstance(s, str) and s.strip() for s in key):
            raise ValueError("Missing module/ECU identity")
        if key in result:
            raise ValueError("Duplicate module/ECU identity")
        state = module.get("scan_state")
        if not isinstance(state, str) or state not in SCAN_STATES:
            raise ValueError("Invalid scan state")
        faults = module.get("faults")
        if not isinstance(faults, list):
            raise ValueError("Invalid fault list")
        if faults and state in ("no_response", "unsupported"):
            raise ValueError("Inconsistent fault list and scan state")
        records = {}
        for fault in faults:
            if not isinstance(fault, dict):
                raise ValueError("Invalid fault")
            code, status = fault.get("code"), fault.get("status")
            if not isinstance(code, str) or not CODE.fullmatch(code):
                raise ValueError("Invalid fault code")
            if not isinstance(status, str) or status not in STATUSES:
                raise ValueError("Invalid fault status")
            if code in records:
                raise ValueError("Duplicate fault code in same ECU")
            records[code] = status
        result[key] = (state, records)
    return vehicle, result

def compare(previous, current):
    vehicle, before = inventory(previous)
    vehicle2, after = inventory(current)
    if vehicle != vehicle2:
        raise ValueError("Reports refer to different vehicles")
    events = []
    for key in sorted(before.keys() | after.keys()):
        old_state, old = before.get(key, ("not_scanned", {}))
        new_state, new = after.get(key, ("not_scanned", {}))
        for code in sorted(old.keys() | new.keys()):
            if code in old and code in new:
                event = "unchanged" if old[code] == new[code] else "status_changed"
            elif code in new:
                event = "newly_observed" if old_state == "complete" else "previously_unverified"
            else:
                event = "not_observed" if new_state == "complete" else "current_unverified"
            events.append(dict(module_id=key[0], ecu_id=key[1], code=code,
                               before=old.get(code), after=new.get(code),
                               previous_scan=old_state, current_scan=new_state,
                               event=event))
    return {"schema_version": 1, "events": events,
            "note": "Not observed does not mean repaired. No vehicle changes performed."}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous")
    parser.add_argument("current")
    args = parser.parse_args()
    with open(args.previous, encoding="utf-8") as f:
        previous = json.load(f)
    with open(args.current, encoding="utf-8") as f:
        current = json.load(f)
    print(json.dumps(compare(previous, current), ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
