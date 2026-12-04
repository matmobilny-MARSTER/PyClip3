"""Unified offline Clio II report. Does not access or modify any vehicle."""
import argparse
import json
from tools.clio_report import summarize
from tools.clio_fault_history import inventory, compare
from tools.clio_uch_inventory import build_inventory

MODULES = ("engine", "uch", "abs", "airbag", "eps", "instrument_cluster", "hvac")

def build_report(session, previous=None):
    if not isinstance(session, dict) or session.get("schema_version") != 1:
        raise ValueError("Invalid session schema")
    faults = session.get("fault_inventory")
    vehicle, entries = inventory(faults)
    samples = session.get("samples", [])
    if not isinstance(samples, list):
        raise ValueError("Invalid samples")
    # Keep historical sources separate and reject unmatched ECU identities.
    responding = {ecu for (_, ecu), (state, _) in entries.items()
                  if state in ("complete", "partial")}
    accepted, unlinked = [], 0
    for sample in samples:
        if not isinstance(sample, dict):
            accepted.append(sample)
        elif not isinstance(sample.get("ecu_id"), str) or sample["ecu_id"] not in responding:
            unlinked += 1
        else:
            accepted.append(sample)
    stats = summarize(accepted)
    identities = {(m['module_id'], m['ecu_id']): m.get('identity')
                  for m in faults['modules']}
    modules = []
    for module in (*MODULES, *sorted({key[0] for key in entries} - set(MODULES))):
        records = [{"ecu_id": ecu, "scan_state": state,
                    "identity": identities.get((mid, ecu)),
                    "faults": [{"code": c, "status": s} for c, s in sorted(codes.items())]}
                   for (mid, ecu), (state, codes) in sorted(entries.items()) if mid == module]
        modules.append({"module_id": module, "records": records,
                        "state": "recorded" if records else "not_scanned"})
    uch = session.get("uch_inventory")
    uch_report = None
    if uch is not None:
        uch_report = build_inventory(uch)
        key = ("uch", uch_report["ecu_id"])
        if uch_report["ecu_id"] is not None and key not in entries:
            raise ValueError("UCH identity differs from fault inventory")
        if uch_report["scan_state"] in ("complete", "partial"):
            if key not in entries or entries[key][0] not in ("complete", "partial"):
                raise ValueError("UCH observations need matching responding ECU")
    return {"schema_version": 1, "vehicle_id": vehicle,
            "profile": "renault-clio-ii-x65-2003-12-16v",
            "modules": modules, "parameters": stats,
            "unlinked_samples": unlinked, "uch": uch_report,
            "fault_changes": compare(previous, faults) if previous is not None else None,
            "read_only": True, "note": "Recorded data only. Missing observations do not prove absence of faults or features."}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session")
    parser.add_argument("--previous")
    args = parser.parse_args()
    with open(args.session, encoding="utf-8") as f:
        session = json.load(f)
    previous = None
    if args.previous:
        with open(args.previous, encoding="utf-8") as f:
            previous = json.load(f)
    print(json.dumps(build_report(session, previous), ensure_ascii=False, indent=2, allow_nan=False))

if __name__ == "__main__":
    main()
