"""Offline summaries of recorded MAT OBD2 samples; no vehicle communication."""
import argparse
import json
import statistics
from collections import defaultdict

from tools.clio_units import UNITS, numeric, supported_unit, normalize_value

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
        unit = row.get("unit")
        if not supported_unit(key, unit):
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
        try:
            value = normalize_value(key, unit, row["value"])
        except ValueError:
            rejected["conversion_failed"] += 1
            continue
        groups[(key, ecu, source)].append((t, value, unit))
    output = []
    for (key, ecu, source), pairs in sorted(groups.items()):
        # Conflicting samples with the same timestamp are excluded.
        by_time = defaultdict(set)
        units_by_time = defaultdict(set)
        for t, value, unit in pairs:
            by_time[t].add(value)
            units_by_time[t].add(unit)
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
            "input_units": sorted({u for t, _ in clean for u in units_by_time[t]}),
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
