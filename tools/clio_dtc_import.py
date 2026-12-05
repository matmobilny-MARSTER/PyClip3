"""Validate local DDT metadata export and link only explicit identity candidates."""
from tools.clio_storage import decode_session
from tools.clio_dtc_source import SHA256, MAX_CODES, raw_id, lookup
from tools.clio_catalog_link import validate_catalog
from tools.clio_db_catalog import match_identity

FLAGS = ("source_label_present", "context_declared", "context_reference_found")
ROOT = {"schema_version", "definition_sha256", "identity_verified",
        "code_domain", "df_mapping", "read_only", "records"}


def decode_index(text):
    raw = decode_session(text)
    digest = raw.get("definition_sha256")
    if (set(raw) != ROOT or type(raw.get("schema_version")) is not int
            or raw["schema_version"] != 1 or not isinstance(digest, str)
            or not SHA256.fullmatch(digest) or raw["identity_verified"] is not False
            or raw["read_only"] is not True or raw["code_domain"] != "ddt_raw_decimal"
            or raw["df_mapping"] != "unverified"):
        raise ValueError("Invalid source index")
    records = raw["records"]
    if not isinstance(records, dict) or len(records) > MAX_CODES:
        raise ValueError("Invalid record collection")
    clean = {}
    for key, row in records.items():
        number = raw_id(key)
        if (key != str(number) or not isinstance(row, dict)
                or set(row) != {"raw_ddt_id", *FLAGS}
                or type(row["raw_ddt_id"]) is not int or row["raw_ddt_id"] != number
                or any(type(row[k]) is not bool for k in FLAGS)
                or (row["context_reference_found"] and not row["context_declared"])):
            raise ValueError("Invalid source record")
        clean[number] = dict(row)
    return {**raw, "records": clean}


def association(index, report, catalog, synthetic=False):
    """Match against a validated local X65 catalogue; never claim physical identity."""
    if synthetic or (report and report.get("vehicle_id") == "DEMO-SYNTHETIC"):
        return {"status": "synthetic", "count": 0}
    if catalog is None:
        return {"status": "no_catalog", "count": 0}
    catalog = validate_catalog(catalog)
    digest = index["definition_sha256"]
    row = next((r for r in catalog["unique_files"] if r["sha256"] == digest), None)
    if row is None:
        return {"status": "definition_not_in_catalog", "count": 0}
    if row["xml_elements"]["dtc"] != len(index["records"]):
        return {"status": "count_mismatch", "count": 0}
    if catalog["unreadable_targets"]:
        return {"status": "incomplete_catalog", "count": 0}
    if report is None:
        return {"status": "no_report", "count": 0}
    count = 0
    for module in report["modules"]:
        for record in module["records"]:
            if record["scan_state"] not in ("complete", "partial"):
                continue
            identity = record.get("identity")
            observed = identity.get("ddt") if isinstance(identity, dict) else None
            match = match_identity(catalog, observed)
            if match["status"] == "unique_candidate" and match["candidates"] == [digest]:
                count += 1
    return {"status": "unique_candidate" if count == 1 else (
        "multiple_records" if count > 1 else "no_unique_match"), "count": count}


STATUS = {
    "synthetic": "Raport symulowany — dopasowanie pominięte.",
    "no_catalog": "Brak lokalnego katalogu X65 — dopasowanie niemożliwe.",
    "definition_not_in_catalog": "Skrót definicji nie występuje w katalogu X65.",
    "count_mismatch": "Niezgodna liczba DTC względem katalogu X65.",
    "incomplete_catalog": "Niekompletny katalog X65.",
    "no_report": "Brak raportu sesji.",
    "unique_candidate": "Jeden kandydat zgodny z pełną identyfikacją DDT w zapisanym raporcie.",
    "multiple_records": "Więcej niż jeden zgodny rekord raportu — brak jednoznaczności.",
    "no_unique_match": "Brak jednoznacznego dopasowania w zapisanym raporcie.",
}


def index_text(index, code, report=None, catalog=None, synthetic=False):
    assoc = association(index, report, catalog, synthetic)
    lines = ["INDEKS ŹRÓDŁOWY DDT — OFFLINE",
             "SHA-256: " + index["definition_sha256"],
             "Liczba rekordów: " + str(len(index["records"])),
             STATUS[assoc["status"]],
             "Dane importowane nie potwierdzają fizycznej tożsamości ECU.",
             "Brak mapowania na Renault DF / OBD P."]
    if code:
        result = lookup(index, code)
        record = result["record"]
        if record is None:
            lines.append("Identyfikator nie występuje w tej definicji; nie oznacza braku usterki.")
        else:
            lines.extend(["ID DDT: " + str(result["raw_ddt_id"]),
                          "Etykieta źródłowa: " + ("jest" if record["source_label_present"] else "brak"),
                          "Kontekst: " + ("zadeklarowany" if record["context_declared"] else "brak"),
                          "Odwołanie do kontekstu: " + ("znalezione" if record["context_reference_found"] else "nie znaleziono")])
    return "\n".join(lines)
