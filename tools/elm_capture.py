"""Classify recorded ELM-style simulator responses without any device I/O."""
import re

MAX_CAPTURE = 8192
MAX_LINES = 128
STATUS = {"NO DATA": "no_data", "UNABLE TO CONNECT": "no_connection",
          "STOPPED": "interrupted", "BUS ERROR": "bus_error",
          "CAN ERROR": "bus_error", "BUFFER FULL": "overflow",
          "DATA ERROR": "data_error", "?": "unsupported",
          "OK": "acknowledged"}
HEX = re.compile(r"(?:[0-9A-F]{2})(?: *[0-9A-F]{2})*", re.ASCII)

def classify_capture(capture):
    if not isinstance(capture, str) or len(capture) > MAX_CAPTURE:
        raise ValueError("Invalid or oversized capture")
    if any(ord(c) < 32 and c not in "\r\n\t" for c in capture):
        raise ValueError("Invalid control character")
    # Only a final prompt marks a complete single recorded response.
    if capture.count(">") != 1 or not capture.rstrip().endswith(">"):
        return {"status": "incomplete_or_multiple", "frames": []}
    lines = [line.strip().upper() for line in capture.rstrip()[:-1].splitlines()
             if line.strip()]
    if len(lines) > MAX_LINES:
        raise ValueError("Too many lines")
    frames, statuses, unknown = [], [], []
    for line in lines:
        if line.startswith("SEARCHING") and line.rstrip(".") == "SEARCHING":
            continue
        if line in STATUS:
            statuses.append(STATUS[line])
        elif HEX.fullmatch(line):
            frames.append(line.replace(" ", ""))
        else:
            unknown.append(line)
    if unknown or (frames and statuses) or len(set(statuses)) > 1:
        return {"status": "ambiguous", "frames": []}
    if statuses:
        return {"status": statuses[0], "frames": []}
    if frames:
        return {"status": "unverified_hex", "frames": frames}
    return {"status": "empty", "frames": []}
