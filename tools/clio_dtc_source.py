"""Local DDT DTC index, scoped to a caller-selected definition hash.
No DF/P mapping, ECU requests, transport or automatic identity selection.
"""
import argparse
import json
import re
from pathlib import Path
from tools.clio_db_catalog import read_xml, tag

SHA256 = re.compile(r"[0-9a-f]{64}", re.ASCII)
DECIMAL = re.compile(r"[0-9]{1,5}", re.ASCII)
MAX_CODES = 65536


def raw_id(text):
    if not isinstance(text, str) or not DECIMAL.fullmatch(text):
        raise ValueError("Expected decimal source DTC, not a DF/P code")
    value = int(text)
    if value > 65535:
        raise ValueError("Source DTC outside uint16")
    return value


def inventory(path, expected_sha256):
    if not isinstance(expected_sha256, str) or not SHA256.fullmatch(expected_sha256):
        raise ValueError("Expected lowercase SHA-256")
    root, digest = read_xml(Path(path))
    if digest != expected_sha256:
        raise ValueError("Definition hash mismatch")
    records = {}
    requests = {n.get("Name") for n in root.iter()
                if tag(n) == "request" and n.get("Name")}
    for devices in root.iter():
        if tag(devices) != "devices":
            continue
        for node in devices:
            if tag(node) != "device" or not node.get("DTC"):
                continue
            key = raw_id(node.get("DTC"))
            if key in records or len(records) >= MAX_CODES:
                raise ValueError("Duplicate or excessive DTC records")
            context = node.get("FreezeFrame", "").strip()
            records[key] = {"raw_ddt_id": key,
                            "source_label_present": bool(node.get("Name", "").strip()),
                            "context_declared": bool(context),
                            "context_reference_found": bool(context and context in requests)}
    return {"schema_version": 1, "definition_sha256": digest,
            "identity_verified": False, "code_domain": "ddt_raw_decimal",
            "df_mapping": "unverified", "read_only": True, "records": records}


def lookup(index, code):
    key = raw_id(code)
    record = index["records"].get(key)
    return {"status": "source_record_found" if record is not None else "not_in_definition",
            "definition_sha256": index["definition_sha256"],
            "code_domain": "ddt_raw_decimal", "raw_ddt_id": key,
            "identity_verified": False, "df_mapping": "unverified",
            "record": record}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml", help="Locally held DDT definition")
    parser.add_argument("sha256", help="Expected hash of the selected definition")
    parser.add_argument("--code", help="Decimal DDT source identifier (not DF/P)")
    args = parser.parse_args()
    result = inventory(args.xml, args.sha256)
    if args.code is not None:
        result = lookup(result, args.code)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
