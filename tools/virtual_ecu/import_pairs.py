"""Convert reviewed local request/response TSV into an offline replay fixture.

This deliberately does not guess raw PyRen/PyClip/Torque log formats.
No identifiers, timestamps, transport addresses or raw log text are emitted.
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path
from replay import READ_COMMANDS, STATUSES, MAX_BYTES, MAX_SAMPLES, Replay, validate_sample

MAX_INPUT = 1024 * 1024

def convert(text):
    if len(text.encode("utf-8")) > MAX_INPUT:
        raise ValueError("input too large")
    samples = []
    counts = Counter()
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 2 or len(line) > 512:
            counts["malformed"] += 1
            continue
        cmd, reply = parts
        cmd = "".join(cmd.upper().split())
        if cmd not in READ_COMMANDS:
            counts["unsupported"] += 1
            continue
        response = reply.strip().upper()
        if response not in STATUSES:
            compact = "".join(response.split())
            if not re.fullmatch(r"(?:[0-9A-F]{2}){1,32}", compact):
                counts["invalid_response"] += 1
                continue
            response = " ".join(compact[i:i+2] for i in range(0, len(compact), 2))
        try:
            validate_sample(cmd, response)
        except ValueError:
            counts["invalid_response"] += 1
            continue
        samples.append({"command": cmd, "response": response})
        counts["accepted"] += 1
        if len(samples) > MAX_SAMPLES:
            raise ValueError("sample limit exceeded")
    doc = {"version": 1, "samples": samples}
    Replay(doc)
    encoded = json.dumps(doc, separators=(",", ":"), ensure_ascii=True) + "\n"
    if len(encoded.encode("ascii")) > MAX_BYTES:
        raise ValueError("output exceeds replay size limit")
    return encoded, dict(sorted(counts.items()))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.input.resolve() == args.output.resolve():
        parser.error("input and output must be distinct")
    try:
        with args.input.open("rb") as stream:
            raw = stream.read(MAX_INPUT + 1)
        if len(raw) > MAX_INPUT:
            raise ValueError("input too large")
        output, counts = convert(raw.decode("utf-8-sig"))
        # Exclusive create: never overwrite the source or an existing fixture.
        with args.output.open("x", encoding="ascii", newline="\n") as stream:
            stream.write(output)
    except (OSError, UnicodeError, ValueError):
        parser.exit(2, "Import rejected; inspect input format, limits and output path locally.\n")
    print(json.dumps(counts, sort_keys=True))

if __name__ == "__main__":
    main()
