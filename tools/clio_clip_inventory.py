"""Offline CLIP 149 CAB preflight and extracted X65 candidate inventory.

This module never executes the installer, transmits ECU commands, or publishes data.
A filename match is a candidate, not an ECU identification.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import xml.etree.ElementTree as ET
from tools.clio_db_catalog import read_xml, tag

CAB_NAMES = ("data1.cab", "data1.hdr", "data2.cab")
X65_TOKEN = re.compile(r"(?<![A-Z0-9])(?:X65|B65|C65|L65|BB0W)(?![A-Z0-9])", re.I | re.ASCII)
UCH_NAME = re.compile(r"UCHX65P[0-9]+\.INI", re.I | re.ASCII)
TCOM_NAME = re.compile(r"TCOM_067\.XML", re.I | re.ASCII)
MAX_FILES = 200_000
MAX_INI = 16 * 1024 * 1024

def fingerprint(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Not a regular local file")
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        signature = f.read(4)
        digest.update(signature)
        size += len(signature)
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return {"size": size, "sha256": digest.hexdigest()}, signature

def cab_preflight(folder):
    folder = Path(folder)
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError("Invalid CAB directory")
    records = {}
    for name in CAB_NAMES:
        path = folder / name
        try:
            row, signature = fingerprint(path)
            row["status"] = "installshield_signature" if signature == b"ISc(" else "invalid_signature"
        except (OSError, ValueError):
            row = {"status": "missing_or_unreadable"}
        records[name] = row
    return {"schema_version": 1, "kind": "clip_cab_preflight", "files": records,
            "all_present_with_signature": all(r["status"] == "installshield_signature" for r in records.values()),
            "extracted": False, "vehicle_match": "unverified"}

def filename_candidate(name):
    if UCH_NAME.fullmatch(name):
        return "uch_x65_filename"
    if TCOM_NAME.fullmatch(name):
        return "tcom_067_filename"
    if X65_TOKEN.search(name):
        return "platform_filename"
    return None

def explicit_xml_project(doc):
    for node in doc.iter():
        if tag(node) not in ("project", "platform", "vehicleproject"):
            continue
        if (node.text or "").strip().upper() == "X65":
            return True
        if any(k.casefold() in ("name", "code", "id") and v.strip().upper() == "X65"
               for k, v in node.attrib.items()):
            return True
    return False

def extracted_inventory(folder):
    root = Path(folder)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Invalid extraction directory")
    files = 0
    skipped = 0
    errors = 0
    def fail(_error):
        nonlocal errors
        errors += 1
    candidates = {}
    for current, dirs, names in os.walk(root, followlinks=False, onerror=fail):
        dirs[:] = sorted(d for d in dirs if not (Path(current) / d).is_symlink())
        for name in sorted(names):
            files += 1
            if files > MAX_FILES:
                raise ValueError("Extraction exceeds scan limit")
            path = Path(current) / name
            kind = filename_candidate(name)
            if path.suffix.casefold() not in (".xml", ".ini"):
                continue
            try:
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode):
                    skipped += 1
                    continue
                if path.suffix.casefold() == ".xml":
                    doc, digest = read_xml(path)
                    explicit = explicit_xml_project(doc)
                    if not kind and not explicit:
                        continue
                    size = info.st_size
                    parse = "xml_parsed"
                else:
                    if not kind:
                        continue
                    if info.st_size > MAX_INI:
                        raise ValueError("INI exceeds scan limit")
                    data, _ = fingerprint(path)
                    digest, size = data["sha256"], data["size"]
                    explicit, parse = False, "bytes_only"
                row = candidates.setdefault(digest, {"sha256": digest, "size": size,
                    "filename_evidence": [], "explicit_x65_xml": False, "content_status": parse,
                    "copies": 0})
                if kind and kind not in row["filename_evidence"]:
                    row["filename_evidence"].append(kind)
                    row["filename_evidence"].sort()
                row["explicit_x65_xml"] |= explicit
                row["copies"] += 1
            except (OSError, ValueError, ET.ParseError, RuntimeError):
                errors += 1
    return {"schema_version": 1, "kind": "clip_extracted_inventory",
            "files_scanned": files, "unreadable_xml_or_ini": errors,
            "skipped_nonregular": skipped,
            "unique_candidates": sorted(candidates.values(), key=lambda row: row["sha256"]),
            "vehicle_match": "unverified", "read_only": True}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("cab", "extracted"))
    parser.add_argument("directory")
    args = parser.parse_args()
    result = cab_preflight(args.directory) if args.mode == "cab" else extracted_inventory(args.directory)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if (result["all_present_with_signature"] if args.mode == "cab"
                 else result["unreadable_xml_or_ini"] == 0) else 1

if __name__ == "__main__":
    raise SystemExit(main())
