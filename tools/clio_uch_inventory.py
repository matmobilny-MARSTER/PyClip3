"""Read-only inventory of recorded UCH observations; no vehicle I/O."""
import argparse
import json

# Candidate features from project specification, not confirmed ECU definitions.
CATALOG = {
    "auto_lock": ("Automatyczne ryglowanie drzwi", "candidate"),
    "auto_relock": ("Automatyczne ponowne ryglowanie", "candidate"),
    "courtesy_light": ("Czasowe oświetlenie wnętrza", "candidate"),
    "variable_wipers": ("Zmienny interwał wycieraczek", "documented_family"),
    "rear_wiper_reverse": ("Tylna wycieraczka powiązana z biegiem wstecznym", "documented_family"),
    "rain_sensor": ("Czujnik deszczu", "documented_family"),
    "automatic_headlamps": ("Automatyczne światła mijania", "documented_family"),
    "headlamp_washers": ("Spryskiwacze reflektorów", "documented_variant"),
    "daytime_lights": ("Światła dzienne (wariant fabryczny)", "documented_variant"),
    "indicator_sound": ("Sygnał dźwiękowy kierunkowskazów", "candidate"),
    "remote_windows": ("Domykanie szyb pilotem", "unconfirmed"),
    "comfort_indicators": ("Komfortowe kierunkowskazy", "unconfirmed"),
    "extra_wipe": ("Dodatkowe przetarcie po spryskaniu szyby", "documented_variant"),
    "speed_wipers": ("Interwał wycieraczek zależny od prędkości", "documented_variant"),
    "light_sensor": ("Czujnik światła", "documented_variant"),
    "coming_home": ("Coming Home", "unconfirmed"),
}
SCAN_STATES = ("complete", "partial", "no_response", "unsupported")
OBS_STATES = ("observed", "unsupported", "unknown")

def nonempty(x):
    return isinstance(x, str) and bool(x.strip())

def build_inventory(record):
    if not isinstance(record, dict) or record.get("schema_version") != 1:
        raise ValueError("Unsupported schema")
    state = record.get("scan_state")
    if state not in SCAN_STATES:
        raise ValueError("Invalid scan state")
    ecu = record.get("ecu_id")
    family = record.get("family")
    if family not in (None, "N2", "N3", "other"):
        raise ValueError("Invalid UCH family")
    identified = nonempty(ecu)
    observations = record.get("observations")
    if not isinstance(observations, list):
        raise ValueError("Missing observations")
    if observations and (not identified or state not in ("complete", "partial")):
        raise ValueError("Observations require identified responding ECU")
    indexed = {}
    for item in observations:
        if not isinstance(item, dict):
            raise ValueError("Invalid observation")
        key = item.get("feature")
        status = item.get("status")
        if not isinstance(key, str) or key not in CATALOG or key in indexed:
            raise ValueError("Unknown or duplicate feature")
        if status not in OBS_STATES:
            raise ValueError("Invalid observation status")
        value = item.get("value")
        evidence = item.get("evidence")
        if status in ("observed", "unsupported") and not nonempty(evidence):
            raise ValueError("Missing observation provenance")
        if status == "observed" and type(value) is not bool:
            raise ValueError("Observed feature needs boolean state")
        if status != "observed" and value is not None:
            raise ValueError("Unverified feature cannot carry a value")
        indexed[key] = (status, value, evidence)
    rows = []
    for key, (label, catalog_status) in CATALOG.items():
        status, value, evidence = indexed.get(key, ("unknown", None, None))
        rows.append(dict(feature=key, label=label, catalog_status=catalog_status,
                         status=status, value=value, evidence=evidence,
                         catalog_source=("https://www.infoclio.com/pr_eacute_liminaire-244.html"
                                         if catalog_status.startswith("documented_") else None)))
    return dict(schema_version=1, ecu_id=ecu if identified else None,
                family=family if identified else None, scan_state=state,
                features=rows, read_only=True,
                note="Recorded observations only; no configuration changes or ECU access.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record")
    args = parser.parse_args()
    with open(args.record, encoding="utf-8") as f:
        record = json.load(f)
    print(json.dumps(build_inventory(record), ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
