"""Offline summaries of recorded MAT OBD2 samples; no vehicle communication."""
import argparse
import json
import math
import statistics
from collections import defaultdict

UNITS = {
    "engine_speed": "rpm", "vehicle_speed": "km/h", "coolant_temperature": "°C",
    "intake_air_temperature": "°C", "manifold_pressure": "kPa",
    "battery_voltage": "V", "fuel_trim_short": "%",
    "fuel_trim_long": "%", "throttle_position": "%",
    "pedal_position": "%", "lambda_upstream_voltage": "V",
    "lambda_downstream_voltage": "V",
}

def numeric(value):
    return type(value) in (float, int) and math.isfinite(value)

def summarize(samples):
    """Samples: key, unit, value, quality, t_s, source, ecu_id."""
    groups = defaultdict(list)
    rejected = defaultdict(int)
    for row in samples:
        if not isinstance(row, dict):
            rejected["invalid_row"] += 1
            continue
        key = row.get("key")
        if not isinstance(key, str) or key not in UNITS:
            rejected["unknown_parameter"] += 1
            continue
        if row.get("unit") != UNITS[key]:
            rejected["unit_mismatch"] += 1
            continue
        if row.get("quality") != "valid" or not numeric(row.get("value")):
            rejected["invalid_sample"] += 1
            continue
        t = row.get("t_s")
        if not numeric(t) or t < 0:
            rejected["invalid_time"] += 1
            continue
        ecu, source = row.get("ecu_id"), row.get("source")
        if not all(isinstance(s, str) and s.strip() for s in (ecu, source)):
            rejected["missing_provenance"] += 1
            continue
        groups[(key, ecu, source)].append((t, row["value"]))
    output = []
    for (key, ecu, source), pairs in sorted(groups.items()):
        # Conflicting samples with the same timestamp are excluded.
        by_time = defaultdict(set)
        for t, value in pairs:
            by_time[t].add(value)
        clean = []
        for t, values in sorted(by_time.items()):
            if len(values) != 1:
                rejected["conflicting_timestamp"] += len(values)
                continue
            clean.append((t, next(iter(values))))
        if not clean:
            continue
        values = [v for _, v in clean]
        output.append({
            "key": key, "unit": UNITS[key], "ecu_id": ecu, "source": source,
            "count": len(values), "duration_s": clean[-1][0] - clean[0][0],
            "minimum": min(values), "maximum": max(values),
            "mean": statistics.mean(values), "median": statistics.median(values),
            "stddev": statistics.pstdev(values),
            "first": values[0], "last": values[-1],
            "delta": values[-1] - values[0],
        })
    return {"schema_version": 1, "series": output, "rejected": dict(rejected),
            "interpretation": "Descriptive statistics only; not a fault diagnosis."}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session_json")
    args = parser.parse_args()
    with open(args.session_json, encoding="utf-8") as handle:
        rows = json.load(handle)
    if not isinstance(rows, list):
        parser.error("Expected a JSON array of samples")
    print(json.dumps(summarize(rows), ensure_ascii=False, indent=2, allow_nan=False))

if __name__ == "__main__":
    main()
