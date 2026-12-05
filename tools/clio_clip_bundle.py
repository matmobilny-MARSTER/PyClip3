"""Local, offline CLIP ABS candidate label importer. No transport or OEM data bundled."""
import argparse
import hashlib
import json
from pathlib import Path
from tools.clio_clip_legacy import parse_faults, DF
from tools.clio_storage import decode_session

V01_SHA = "c988230a503726660dfe0f9c9d297a7d1c49f50fbefad7a29a19e47b318168bd"
BQM_SHA = "949d5ac30d5420d8c9f6cb7ba1339db0233999b286a83680d0203ee38c53ebc5"
ROOT = {"schema_version", "profile_id", "module", "source_sha256",
        "dictionary_sha256", "physical_identity_verified", "labels"}
MAX_BQM = 8 * 1024 * 1024
MAX_LABEL = 512


def checked_bytes(path, expected, limit):
    with Path(path).open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Source size or hash mismatch")
    return raw


def decode_bqm(raw):
    """Bounded decoder for the observed BQM table structure; strict UTF-16."""
    if not isinstance(raw, bytes) or not 32 <= len(raw) <= MAX_BQM:
        raise ValueError("Invalid BQM size")
    masked = raw[0] in (0x55, 0xbd)

    def u16(p):
        if p < 0 or p + 2 > len(raw):
            raise ValueError("BQM pointer outside file")
        word = int.from_bytes(raw[p:p+2], "little")
        return word ^ ((p & 65535) ^ 0x5555) if masked else word

    def u32(p):
        return u16(p) | (u16(p+2) << 16)

    def string(p, n):
        if n > 65536 or p < 0 or p + 2*n > len(raw):
            raise ValueError("Invalid BQM string span")
        return b"".join(u16(i).to_bytes(2, "little")
                        for i in range(p, p+2*n, 2)).decode("utf-16-le").strip()

    start = u32(24 + 2*u32(20))
    end = u32(start - 8)
    if not 8 <= start <= end <= len(raw):
        raise ValueError("Invalid BQM table span")
    p, labels = start, {}
    while p < end:
        if p+12 > end or len(labels) >= 50000:
            raise ValueError("Invalid BQM record count")
        address, size, key_size = u32(p), u32(p+4), u32(p+8)
        if not 1 <= key_size <= 256 or p+12+2*key_size > end:
            raise ValueError("Invalid BQM key span")
        key = string(p+12, key_size)
        if not key or key in labels:
            raise ValueError("Duplicate or empty BQM key")
        labels[key] = string(address, size)
        p += 12+2*key_size
    return labels


def valid_label(value):
    return (isinstance(value, str) and 1 <= len(value) <= MAX_LABEL
            and bool(value.strip()) and all(ord(c) >= 32 and ord(c) != 127 for c in value))


def validate_bundle(raw):
    if (not isinstance(raw, dict) or set(raw) != ROOT
            or type(raw.get("schema_version")) is not int or raw["schema_version"] != 1
            or raw["profile_id"] != "239" or raw["module"] != "abs"
            or raw["source_sha256"] != V01_SHA or raw["dictionary_sha256"] != BQM_SHA
            or raw["physical_identity_verified"] is not False):
        raise ValueError("Invalid candidate bundle")
    labels = raw["labels"]
    if not isinstance(labels, dict) or len(labels) != 14:
        raise ValueError("Unexpected ABS label count")
    if any(not isinstance(k, str) or not DF.fullmatch(k) or not valid_label(v)
           for k, v in labels.items()):
        raise ValueError("Invalid code or label")
    return {**raw, "labels": dict(labels)}


def import_bundle(text):
    return validate_bundle(decode_session(text))


def make_bundle(v01_path, bqm_path):
    """Run on locally held files; output stays local, never upload OEM labels."""
    v01 = checked_bytes(v01_path, V01_SHA, 2*1024*1024)
    bqm = checked_bytes(bqm_path, BQM_SHA, MAX_BQM)
    records = parse_faults(v01.decode("cp1252"))
    dictionary = decode_bqm(bqm)
    if len(dictionary) != 36957 or len(records) != 14:
        raise ValueError("Unexpected source record count")
    result = {row["df"]: dictionary.get(row["label_key"], "") for row in records.values()}
    return validate_bundle({"schema_version": 1, "profile_id": "239", "module": "abs",
                            "source_sha256": V01_SHA, "dictionary_sha256": BQM_SHA,
                            "physical_identity_verified": False, "labels": result})


def candidate_faults(bundle, report, synthetic=False):
    """Only explicit recorded CLIP candidate ID; never infer it from DDT or address."""
    bundle = validate_bundle(bundle)
    if report is None or synthetic or report.get("vehicle_id") == "DEMO-SYNTHETIC":
        return []
    matches = []
    for module in report["modules"]:
        if module["module_id"] != "abs":
            continue
        for record in module["records"]:
            identity = record.get("identity")
            clip = identity.get("clip") if isinstance(identity, dict) else None
            if (record.get("scan_state") in ("complete", "partial")
                    and isinstance(clip, dict) and clip.get("profile_id") == "239"
                    and clip.get("definition_sha256") == V01_SHA):
                matches.append(record)
    if len(matches) != 1:
        return []
    return [{"code": f["code"], "label": bundle["labels"][f["code"]],
             "status": "local_candidate", "physical_identity_verified": False}
            for f in matches[0]["faults"] if f["code"] in bundle["labels"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("v01")
    parser.add_argument("bqm")
    parser.add_argument("output")
    args = parser.parse_args()
    bundle = make_bundle(args.v01, args.bqm)
    with Path(args.output).open("x", encoding="utf-8") as stream:
        json.dump(bundle, stream, ensure_ascii=False, indent=2)
    print("Local bundle: 14 candidate labels; no physical identity verification.")


if __name__ == "__main__":
    main()
