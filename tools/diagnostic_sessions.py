"""Local diagnostic snapshots, measurements and exports."""
import csv
import io
import json
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from uuid import uuid4

from tools.clio_storage import write_atomic
from tools.elm_console import COMMANDS


class LiveMeasurements:
    def __init__(self, parameters=None):
        self.started = monotonic()
        self.samples = deque(maxlen=4000)
        self.statistics = {}
        self.parameters = parameters or {}

    def add(self, command, value, now=None):
        elapsed = (monotonic() if now is None else now) - self.started
        self.samples.append((round(elapsed, 3), command, value))
        minimum, maximum, total, count = self.statistics.get(command, (value, value, 0, 0))
        self.statistics[command] = (min(minimum, value), max(maximum, value), total + value, count + 1)

    @staticmethod
    def poll_delay(minimum, previous, latency, valid):
        if not valid:
            return min(4.0, max(minimum, previous * 1.6))
        return min(4.0, max(minimum, latency * 1.5, previous * .8))

    def timelines(self, commands, start):
        rows = {command: deque(maxlen=150) for command in commands}
        for elapsed, command, value in reversed(self.samples):
            if elapsed < start:
                break
            if command in rows and len(rows[command]) < rows[command].maxlen:
                rows[command].appendleft((elapsed, value))
        return rows

    def report(self):
        return {
            "samples": list(self.samples),
            "parameters": self.parameters,
            "statistics": {
                command: {"minimum": lo, "maximum": hi, "mean": total / count, "count": count}
                for command, (lo, hi, total, count) in self.statistics.items()
            },
        }


def diagnostic_report(title, summary, protocol=None, measurements=None):
    return {"schema_version": 1, "source": "live_elm327",
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "title": title, "summary": summary, "protocol": protocol,
            **(measurements.report() if measurements else {"samples": [], "statistics": {}})}


def export_report(report, format):
    labels = COMMANDS | report.get("parameters", {})
    if format == "json":
        return json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if format == "csv":
        out = io.StringIO(newline="")
        writer = csv.writer(out)
        writer.writerow(("czas_s", "polecenie", "parametr", "wartość", "jednostka"))
        for elapsed, command, value in report["samples"]:
            code, label, unit = labels[command]
            writer.writerow((elapsed, code, label, value, unit))
        if not report["samples"]:
            writer.writerow(("data", "protokół", "wynik"))
            writer.writerow((report["created_utc"], report["protocol"] or "", report["summary"]))
        if report.get("renault_frames"):
            writer.writerow(("adres_kwp", "żądanie", "odpowiedź_surowa"))
            for frame in report["renault_frames"]:
                writer.writerow((frame["address"], frame["request"], frame["response"]))
        return out.getvalue()
    if format != "txt":
        raise ValueError("Nieznany format eksportu")
    lines = [report["title"], report["created_utc"], report["summary"]]
    for command, stats in report["statistics"].items():
        _, label, unit = labels[command]
        lines.append(f"{label} • min {stats['minimum']:g} • maks {stats['maximum']:g}"
                     f" • średnia {stats['mean']:g} {unit} ({stats['count']} próbek)")
    lines.extend(f"{elapsed:g} s\t{command}\t{value:g} {labels[command][2]}"
                 for elapsed, command, value in report["samples"])
    if report.get("renault_frames"):
        lines.append("Surowe odpowiedzi Renault")
        for frame in report["renault_frames"]:
            lines.append(f"{frame['address']} • {frame['request']} → {frame['response'].strip()}")
    return "\n".join(lines) + "\n"


def save_report(directory, report):
    prefix = report["created_utc"].replace(":", "").replace("+00:00", "Z")
    name = f"{prefix}_{uuid4().hex[:8]}.json"
    path = Path(directory) / "diagnostics" / name
    write_atomic(path, export_report(report, "json"))
    return path


def recent_reports(directory):
    folder = Path(directory) / "diagnostics"
    names = sorted(folder.glob("*.json"), reverse=True)[:30]
    for path in names:
        try:
            if path.stat().st_size <= 1024 * 1024:
                report = json.loads(path.read_text(encoding="utf-8"))
                if report.get("source") == "live_elm327":
                    yield report
        except (OSError, ValueError, AttributeError):
            continue
