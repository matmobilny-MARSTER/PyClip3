"""Strict replay of normalized read-only samples; never a hardware transport."""
import json
import re
from collections import defaultdict, deque
from pathlib import Path
from types import MappingProxyType

READ_COMMANDS = frozenset({"0100", "0105", "010C", "010D", "03"})
STATUSES = frozenset({"NO DATA", "BUS ERROR"})
LENGTHS = {"0100": 6, "0105": 3, "010C": 4, "010D": 3}
MAX_BYTES = 256 * 1024
MAX_SAMPLES = 4096

def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result

def validate_sample(command, response):
    if not isinstance(command, str) or command not in READ_COMMANDS:
        raise ValueError("unsupported read command")
    if not isinstance(response, str):
        raise ValueError("response must be a string")
    if response in STATUSES:
        return response
    if len(response) > 95 or not re.fullmatch(r"[0-9A-F]{2}(?: [0-9A-F]{2})*", response):
        raise ValueError("response must be normalized uppercase hex")
    data = bytes.fromhex(response)
    prefix = bytes.fromhex("43" if command == "03" else "41" + command[2:])
    if not data.startswith(prefix):
        raise ValueError("unexpected response prefix")
    if command in LENGTHS and len(data) != LENGTHS[command]:
        raise ValueError("unexpected response length")
    if command == "03" and (len(data) < 3 or len(data) % 2 != 1):
        raise ValueError("unexpected synthetic DTC length")
    return response

class Replay:
    def __init__(self, document):
        if not isinstance(document, dict) or set(document) != {"version", "samples"}:
            raise ValueError("only version and samples are permitted")
        if type(document["version"]) is not int or document["version"] != 1:
            raise ValueError("unsupported fixture version")
        samples = document["samples"]
        if not isinstance(samples, list) or not 1 <= len(samples) <= MAX_SAMPLES:
            raise ValueError("invalid sample count")
        grouped = defaultdict(list)
        for sample in samples:
            if not isinstance(sample, dict) or set(sample) != {"command", "response"}:
                raise ValueError("unexpected sample fields")
            command = sample["command"]
            grouped[command if isinstance(command, str) else ""] .append(
                validate_sample(command, sample["response"]))
        self.samples = MappingProxyType({key: tuple(value) for key, value in grouped.items()})

    @classmethod
    def load(cls, path):
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("fixture too large")
        return cls(json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object))

    def cursor(self):
        return ReplayCursor(self.samples)

class ReplayCursor:
    def __init__(self, samples):
        self.queues = {key: deque(value) for key, value in samples.items()}

    def next(self, command):
        if command not in READ_COMMANDS:
            raise ValueError("unsupported read command")
        queue = self.queues.get(command)
        return queue.popleft() if queue else "NO DATA"
