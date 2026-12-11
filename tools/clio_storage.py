"""Bounded local session storage for the offline MAT OBD2 preview."""
import json
import os
from pathlib import Path
import tempfile

MAX_INPUT = 512 * 1024

def decode_session(text):
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_INPUT:
        raise ValueError("Invalid or oversized report")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result
    def invalid_constant(value):
        raise ValueError("Nonfinite JSON constant")
    raw = json.loads(text, object_pairs_hook=unique, parse_constant=invalid_constant)
    if not isinstance(raw, dict):
        raise ValueError("Expected session object")
    return raw

def load_last(directory):
    path = Path(directory) / "last_session.json"
    with path.open("rb") as handle:
        payload = handle.read(MAX_INPUT + 1)
    if len(payload) > MAX_INPUT:
        raise ValueError("Oversized report")
    return decode_session(payload.decode("utf-8"))

def save_last(directory, session):
    if not isinstance(session, dict):
        raise ValueError("Invalid session")
    if session.get("synthetic") is True or session.get("fault_inventory", {}).get("vehicle_id") == "DEMO-SYNTHETIC":
        raise ValueError("Synthetic demo cannot replace saved session")
    text = json.dumps(session, ensure_ascii=False, allow_nan=False)
    decode_session(text)
    write_atomic(Path(directory) / "last_session.json", text)


def write_atomic(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            name = handle.name
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if name is not None and os.path.exists(name):
            os.unlink(name)
