"""Read-only inventory of legacy CLIP fault metadata from local V01 text.
No ECU communication, actions, or OEM text distribution.
"""
import re
import hashlib
from pathlib import Path

MAX_BYTES = 2 * 1024 * 1024
SECTION = re.compile(r"\[([A-Z_]+)\]", re.ASCII)
RECORD = re.compile(r"D[0-9]{3,4}", re.ASCII)
DF = re.compile(r"DF[0-9]{3,4}", re.ASCII)
NUM = re.compile(r"[0-9]{1,9}", re.ASCII)


def parse_faults(text):
    if not isinstance(text, str) or len(text) > MAX_BYTES:
        raise ValueError("Invalid source text")
    active = False
    seen_section = False
    records = {}
    seen_df = set()
    for line in text.splitlines():
        line = line.strip()
        header = SECTION.fullmatch(line)
        if header:
            active = header[1] == "DEFAUTS"
            if active:
                if seen_section:
                    raise ValueError("Duplicate fault section")
                seen_section = True
            continue
        if not active or not line or line.startswith(("#", ";")):
            continue
        parts = [s.strip() for s in line.split(":")]
        if not RECORD.fullmatch(parts[0]):
            raise ValueError("Invalid fault record")
        fields = {}
        for part in parts[1:]:
            key, sep, value = part.partition("=")
            if not sep or key.strip() in fields:
                raise ValueError("Invalid or duplicate field")
            fields[key.strip()] = value.strip()
        code, label = fields.get("MR", ""), fields.get("Lib", "")
        if not DF.fullmatch(code) or not NUM.fullmatch(label):
            raise ValueError("Missing explicit DF or label identifier")
        if parts[0] in records or code in seen_df:
            raise ValueError("Duplicate fault identifier")
        seen_df.add(code)
        records[parts[0]] = {"df": code, "label_key": label,
                             "context_declared": bool(fields.get("Ctxt")),
                             "stored_context_declared": bool(fields.get("CtxtMemo"))}
    if not seen_section:
        raise ValueError("Missing DEFAUTS section")
    return records


def inventory(path, expected_sha256):
    with Path(path).open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Source too large")
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_sha256:
        raise ValueError("Definition hash mismatch")
    records = parse_faults(raw.decode("cp1252"))
    return {"schema_version": 1, "source_sha256": digest,
            "code_domain": "clip_legacy_df", "physical_identity_verified": False,
            "read_only": True, "records": records}


def coverage(index, dictionary):
    """Report only label availability; do not export dictionary text."""
    if not isinstance(dictionary, dict):
        raise ValueError("Expected local language dictionary")
    result = {}
    for key, row in index["records"].items():
        label = dictionary.get(row["label_key"])
        result[key] = {"df": row["df"], "label_available":
                       isinstance(label, str) and bool(label.strip())}
    return result
