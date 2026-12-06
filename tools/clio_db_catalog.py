"""Offline X65 source inventory; no vehicle I/O or diagnostic command import."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

AUDIT_SOURCE = "docs/audits/2026-12-04-archive-audit-pl.md"
AUDIT_GROUPS = (
    ("Silnik", 29, 21036, 1241), ("Skrzynia biegów", 7, 5898, 49),
    ("Airbag", 6, 2956, 218), ("ABS/ESP", 4, 249, 8),
    ("Klimatyzacja", 4, 286, 0), ("Wspomaganie", 3, 131, 12),
    ("UCH", 3, 930, 0), ("Audio", 3, 600, 85), ("LPG", 2, 595, 31),
    ("Oświetlenie", 1, 68, 6), ("Nawigacja", 1, 64, 7), ("TPMS", 1, 197, 0),
)
MAX_XML = 16 * 1024 * 1024
MAX_TARGETS = 4096

def tag(element):
    return element.tag.rsplit("}", 1)[-1].casefold()

def read_xml(path):
    with path.open("rb") as f:
        raw = f.read(MAX_XML + 1)
    if len(raw) > MAX_XML:
        raise ValueError("XML too large")
    # Reject DTD/entity declarations even in UTF-16/32 XML.
    clean = raw.replace(b"\x00", b"").upper()
    if b"<!DOCTYPE" in clean or b"<!ENTITY" in clean:
        raise ValueError("DTD/entity declarations not accepted")
    return ET.fromstring(raw), hashlib.sha256(raw).hexdigest()

def is_x65(target):
    # Only explicit project markers, never a substring in an ECU filename.
    for projects in target.iter():
        if tag(projects) not in ("projects", "project"):
            continue
        for node in projects.iter():
            if tag(node) == "x65":
                return True
            if tag(node) == "project":
                if (node.text or "").strip().upper() == "X65":
                    return True
                if any(k.casefold() in ("name", "code", "id") and v.strip().upper() == "X65"
                       for k, v in node.attrib.items()):
                    return True
    return False

def target_path(root, index, href):
    # Paths must be relative to the index and remain inside the selected root.
    if not isinstance(href, str) or not href or ":" in href or "\x00" in href:
        raise ValueError("Invalid target path")
    path = Path(href.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or path.suffix.casefold() != ".xml":
        raise ValueError("Invalid target path")
    result = (index.parent / path).resolve()
    if not result.is_relative_to(root):
        raise ValueError("Target outside selected root")
    return result

IDENT_FIELDS = ("DiagVersion", "Supplier", "Soft", "Version")

def identification_key(values):
    """Exact DDT identifiers only; never infer CLIP program or VDIAG."""
    if not isinstance(values, dict):
        return None
    parts = []
    for field in IDENT_FIELDS:
        value = values.get(field)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9A-Fa-f]{1,16}", value.strip()):
            return None
        parts.append(value.strip().upper())
    return hashlib.sha256("|".join(parts).encode("ascii")).hexdigest()

def identification_keys(tree):
    return {key for node in tree.iter() if tag(node) == "autoident"
            if (key := identification_key(node.attrib)) is not None}

def definition_counts(doc):
    counts = dict.fromkeys(("data", "dtc", "request", "autoident", "scaled", "list"), 0)
    for node in doc.iter():
        name = tag(node)
        if name in counts and name != "dtc":
            counts[name] += 1
        if name == "device" and node.attrib.get("DTC", "").strip():
            counts["dtc"] += 1
    return counts

def match_identity(result, observed):
    """Return candidate definition hashes, not a confirmed physical ECU."""
    key = identification_key(observed)
    if key is None:
        return {"status": "incomplete_or_invalid", "candidates": []}
    candidates = sorted({row["sha256"] for row in result["unique_files"]
                         if key in row.get("identity_keys", [])})
    if result.get("unreadable_targets") != 0:
        status = "incomplete_catalog"
    else:
        status = "unique_candidate" if len(candidates) == 1 else (
            "ambiguous" if candidates else "unmatched")
    return {"status": status, "candidates": candidates}

def inventory(root, index):
    root = Path(root).resolve()
    index = Path(index).resolve()
    if not index.is_relative_to(root):
        raise ValueError("Index outside selected root")
    tree, index_hash = read_xml(index)
    targets = [n for n in tree.iter() if tag(n) == "target"]
    if not targets or len(targets) > MAX_TARGETS:
        raise ValueError("Unsupported index or target count")
    selected = [n for n in targets if is_x65(n)]
    files, errors = {}, 0
    for target in selected:
        href = next((v for k, v in target.attrib.items() if k.casefold() == "href"), None)
        try:
            path = target_path(root, index, href)
            doc, digest = read_xml(path)
            counts = definition_counts(doc)
            keys = identification_keys(target) & identification_keys(doc)
            if digest not in files:
                files[digest] = {"sha256": digest, "xml_elements": counts, "identity_keys": []}
            files[digest]["identity_keys"] = sorted(set(files[digest]["identity_keys"]) | keys)
        except (OSError, ValueError, ET.ParseError, RuntimeError):
            errors += 1
    return {"schema_version": 1, "platform": "X65", "kind": "local_xml_inventory",
            "index_sha256": index_hash, "targets": len(targets),
            "explicit_x65_targets": len(selected), "unreadable_targets": errors,
            "unique_files": sorted(files.values(), key=lambda row: row["sha256"]),
            "vehicle_match": "unverified", "read_only": True,
            "totals": {key: sum(row["xml_elements"][key] for row in files.values())
                       for key in ("data", "dtc", "request", "autoident", "scaled", "list")}}

def catalog_text():
    lines = ["KATALOG BAZ ECU — X65", "",
             "Audyt źródeł: 04.12.2026 (zapisany raport projektu).",
             "DDT: 64 warianty, 33 010 rekordów danych, 1 657 rekordów DTC.",
             "Warianty katalogowe, nie wykryte wyposażenie pojazdu.", "",
             "Grupa | definicje / dane / DTC"]
    lines.extend(f"{name}: {count} / {data} / {dtc}" for name, count, data, dtc in AUDIT_GROUPS)
    lines += ["", "CLIP 149: 18 polskich pakietów DocDB; przypisanie X65 niepotwierdzone.",
              "CLIP 149: odzyskano TCOM 067; jawna platforma X65.",
              "Topologia: 11 grup ECU, 44 odwołania, 27 niepustych identyfikatorów dokumentów.",
              "Indeks Uces: 43/44 jednoznaczne powiązania, 1 niejednoznaczne.",
              "Treści dokumentów i wyposażenie konkretnego pojazdu niepotwierdzone.",
              "Brak automatycznego wyboru ECU lub wysyłania poleceń.",
              "Źródło: " + AUDIT_SOURCE]
    return "\n".join(lines)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", help="Local, legally obtained, extracted DDT directory")
    parser.add_argument("index", help="Path to local eculist.xml")
    args = parser.parse_args()
    print(json.dumps(inventory(args.root, args.index), ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
