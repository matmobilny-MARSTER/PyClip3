"""Validate and link a locally produced X65 inventory to offline session records."""
import re
from tools.clio_storage import decode_session
from tools.clio_db_catalog import match_identity, MAX_TARGETS

COUNTS = ("data", "dtc", "request", "autoident", "scaled", "list")
HASH = re.compile(r"[0-9a-f]{64}", re.ASCII)
LABELS = {
    "unique_candidate": "Jeden kandydat w katalogu (niepotwierdzony fizycznie)",
    "ambiguous": "Wiele kandydatów — brak jednoznacznego dopasowania",
    "unmatched": "Brak dokładnego dopasowania w zaimportowanym katalogu",
    "incomplete_or_invalid": "Brak pełnej identyfikacji DDT",
    "incomplete_catalog": "Katalog niekompletny — nie można potwierdzić dopasowania",
    "not_responding": "Brak potwierdzonej odpowiedzi ECU",
    "synthetic": "Symulacja — dopasowanie pominięte",
}

def count(value):
    return type(value) is int and 0 <= value <= 10_000_000

def digest(value):
    return isinstance(value, str) and HASH.fullmatch(value) is not None

def validate_catalog(raw):
    if (not isinstance(raw, dict) or type(raw.get("schema_version")) is not int
            or raw["schema_version"] != 1 or raw.get("platform") != "X65"
            or raw.get("kind") != "local_xml_inventory" or raw.get("read_only") is not True
            or raw.get("vehicle_match") != "unverified" or not digest(raw.get("index_sha256"))):
        raise ValueError("Invalid X65 catalogue")
    targets, selected, errors = (raw.get(k) for k in
                                 ("targets", "explicit_x65_targets", "unreadable_targets"))
    if not all(count(n) for n in (targets, selected, errors)) or not (
            0 <= errors <= selected <= targets <= MAX_TARGETS and targets > 0):
        raise ValueError("Invalid target counts")
    rows = raw.get("unique_files")
    if not isinstance(rows, list) or len(rows) > selected - errors:
        raise ValueError("Invalid definition count")
    if selected > errors and not rows:
        raise ValueError("Missing definition rows")
    seen, totals, clean = set(), dict.fromkeys(COUNTS, 0), []
    for row in rows:
        if not isinstance(row, dict) or not digest(row.get("sha256")):
            raise ValueError("Invalid definition hash")
        sha = row["sha256"]
        if sha in seen:
            raise ValueError("Duplicate definition")
        seen.add(sha)
        counts, keys = row.get("xml_elements"), row.get("identity_keys")
        if not isinstance(counts, dict) or set(counts) != set(COUNTS) or not all(
                count(v) for v in counts.values()):
            raise ValueError("Invalid XML counts")
        if not isinstance(keys, list) or len(keys) > counts["autoident"] or not all(
                digest(k) for k in keys) or len(set(keys)) != len(keys):
            raise ValueError("Invalid identity keys")
        for key in COUNTS:
            totals[key] += counts[key]
        clean.append({"sha256": sha, "xml_elements": dict(counts), "identity_keys": sorted(keys)})
    given = raw.get("totals")
    if (not isinstance(given, dict) or set(given) != set(COUNTS)
            or not all(type(v) is int for v in given.values()) or given != totals):
        raise ValueError("Inconsistent totals")
    return {"schema_version": 1, "platform": "X65", "kind": "local_xml_inventory",
            "index_sha256": raw["index_sha256"], "targets": targets,
            "explicit_x65_targets": selected, "unreadable_targets": errors,
            "unique_files": sorted(clean, key=lambda x: x["sha256"]),
            "totals": totals, "vehicle_match": "unverified", "read_only": True}

def decode_catalog(text):
    return validate_catalog(decode_session(text))

def report_links(report, catalog, synthetic=False):
    """Only recorded, explicit DDT identity fields; no guesses from CLIP fields."""
    catalog = validate_catalog(catalog)
    links = []
    for module in report["modules"]:
        for record in module["records"]:
            identity = record.get("identity")
            observed = identity.get("ddt") if isinstance(identity, dict) else None
            if synthetic:
                match = {"status": "synthetic", "candidates": []}
            elif record["scan_state"] not in ("complete", "partial"):
                match = {"status": "not_responding", "candidates": []}
            elif not catalog["explicit_x65_targets"]:
                match = {"status": "incomplete_catalog", "candidates": []}
            else:
                match = match_identity(catalog, observed)
            links.append({"module_id": module["module_id"], "ecu_id": record["ecu_id"],
                          "status": match["status"], "candidate_count": len(match["candidates"])})
    return links

def link_text(report, catalog, synthetic=False):
    lines = ["KATALOG LOKALNY DDT — X65",
             f"Definicje: {len(catalog['unique_files'])} | błędy: {catalog['unreadable_targets']}",
             "Importowany katalog nie stanowi dowodu wyposażenia samochodu.",
             "Wyniki odnoszą się wyłącznie do zapisanego raportu.", ""]
    if report is None:
        lines.append("Wczytaj raport sesji, aby porównać identyfikatory.")
    else:
        for link in report_links(report, catalog, synthetic):
            lines.append(f"{link['module_id']} • {link['ecu_id']}\n"
                         f"{LABELS[link['status']]} | kandydaci: {link['candidate_count']}")
    return "\n\n".join(lines)
