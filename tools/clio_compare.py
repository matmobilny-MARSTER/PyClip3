"""Compare two validated offline session reports. Descriptive only."""
from tools.clio_full_report import build_report
from tools.clio_view import PARAM_NAMES

def compare_sessions(previous, current):
    if not isinstance(previous, dict) or not isinstance(current, dict):
        raise ValueError("Expected session objects")
    if (previous.get("synthetic") is True) != (current.get("synthetic") is True):
        raise ValueError("Synthetic and recorded sessions cannot be mixed")
    old, new = build_report(previous), build_report(current)
    if old["vehicle_id"] != new["vehicle_id"]:
        raise ValueError("Different vehicle identities")
    def index(report):
        return {(s["key"], s["ecu_id"], s["source"], s["unit"]): s
                for s in report["parameters"]["series"]}
    a, b = index(old), index(new)
    rows = []
    for key in sorted(a.keys() | b.keys()):
        x, y = a.get(key), b.get(key)
        comparable = x is not None and y is not None
        rows.append(dict(key=key[0], ecu_id=key[1], source=key[2], unit=key[3],
                         previous_mean=x["mean"] if x else None,
                         current_mean=y["mean"] if y else None,
                         previous_count=x["count"] if x else 0,
                         current_count=y["count"] if y else 0,
                         delta_mean=y["mean"]-x["mean"] if comparable else None,
                         state="matched" if comparable else ("current_only" if y else "previous_only")))
    return rows

def comparison_text(previous, current):
    lines = ["Porównanie offline. Różnice statystyczne nie są rozpoznaniem usterki.",
             "Warunki pomiarów mogą być różne."]
    for row in compare_sessions(previous, current):
        name = PARAM_NAMES.get(row["key"], row["key"])
        lines.append(f"{name} • {row['ecu_id']} • {row['source']}")
        if row["state"] == "matched":
            lines.append(f"Średnia: {row['previous_mean']:.2f} → {row['current_mean']:.2f} {row['unit']}")
            lines.append(f"Różnica: {row['delta_mean']:+.2f} {row['unit']} | próbki: {row['previous_count']} / {row['current_count']}")
        else:
            lines.append("Brak odpowiadającej serii w jednej z sesji.")
        lines.append("")
    return "\n".join(lines)
