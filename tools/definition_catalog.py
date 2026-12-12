"""Local definition discovery; metadata is never executed as ECU commands."""
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from tools.clio_catalog_link import decode_catalog, link_text
from tools.clio_clip_bundle import import_bundle, candidate_faults
from tools.clio_db_catalog import catalog_text
from tools.clio_live_identity import recorded_modules_text
from tools.clio_dtc_import import decode_index, index_text
from tools.clio_storage import decode_session, write_atomic

MAX_BYTES = 4 * 1024 * 1024
MAX_NAMES = 2000
MAX_PARAMETERS = 20000
MAX_CACHE_BYTES = 16 * 1024 * 1024

def local(tag):
    return tag.rsplit("}", 1)[-1]

def definition_metadata(root):
    """Extract structural metadata only; never execute imported definitions."""
    sections = {}
    parameters = []
    for group in root.iter():
        kind = local(group.tag)
        if kind in ("Requests", "Datas", "Data", "DataItem", "Scaled", "List",
                    "Sent", "Received", "AutoId", "Target", "Protocol", "Bytes", "Bits"):
            sections[kind] = sections.get(kind, 0) + 1
        if kind != "Data":
            continue
        name = group.attrib.get("Name", "").strip()
        if not name or len(name) > 160:
            continue
        if len(parameters) >= MAX_PARAMETERS:
            raise ValueError("Zbyt wiele parametrów w definicji")
        fields = {}
        for node in group.iter():
            if local(node.tag) not in ("Scaled", "Bytes", "Bits", "List"):
                continue
            for key in ("Unit", "Step", "Offset", "DivideBy", "Format", "Count", "Signed"):
                value = node.attrib.get(key)
                if value is not None and len(value) <= 120:
                    fields[key] = value
        parameters.append({"name": name, "metadata": fields})
    return {"schema": 2, "sections": sections, "parameters": parameters}

def import_ddt(raw):
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("Definicja musi mieć do 4 MiB")
    # Disallow DTD and entities before parsing, including UTF-16 variants.
    probe = raw.replace(b"\x00", b"").upper()
    if b"<!DOCTYPE" in probe or b"<!ENTITY" in probe:
        raise ValueError("Niedozwolony DTD lub encje")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError("Nieprawidłowy XML") from exc
    groups = [n for n in root.iter() if local(n.tag) == "Requests"]
    if not groups:
        raise ValueError("Nie rozpoznano sekcji Requests DDT; format CLIP wymaga osobnego importera")
    names = set()
    for group in groups:
        for node in group:
            if local(node.tag) != "Request":
                continue
            name = node.attrib.get("Name", "").strip()
            if name and len(name) <= 160 and not any(ord(c) < 32 for c in name):
                names.add(name)
            if len(names) > MAX_NAMES:
                raise ValueError("Zbyt wiele definicji")
    if not names:
        raise ValueError("Brak nazw żądań w definicji DDT")
    return {"source": "DDT XML", "sha256": hashlib.sha256(raw).hexdigest(),
            "names": sorted(names, key=str.casefold), **definition_metadata(root)}

def suggestions(catalog, query):
    needle = query.strip().casefold()
    return [name for name in catalog.get("names", []) if needle in name.casefold()][:100]

class DefinitionLibrary:
    """Bounded multi-profile catalogue, deduplicated by source hash."""
    def __init__(self, directory=None):
        self.catalogs = {}
        self.max_profiles = 128
        self.max_names = 50000
        self.folder = Path(directory) / "definitions" if directory is not None else None
        self.x65 = self.clip = self.ddt_codes = None
        if self.folder:
            self.restore()

    def restore(self):
        for path in sorted(self.folder.glob("[0-9a-f]*.json")):
            if len(path.stem) != 64 or len(self.catalogs) >= self.max_profiles:
                continue
            try:
                with path.open("rb") as stream:
                    raw = stream.read(MAX_CACHE_BYTES + 1)
                if len(raw) > MAX_CACHE_BYTES:
                    continue
                row = json.loads(raw)
                names = row["names"]
                if (row["sha256"] == path.stem and isinstance(names, list)
                        and len(names) <= MAX_NAMES and self.count + len(names) <= self.max_names
                        and all(isinstance(n, str) and 1 <= len(n) <= 160 for n in names)):
                    metadata = row.get("parameters", [])
                    if (not isinstance(metadata, list) or len(metadata) > MAX_PARAMETERS
                            or any(not isinstance(p, dict) or not isinstance(p.get("name"), str)
                                   or len(p["name"]) > 160
                                   or not isinstance(p.get("metadata"), dict)
                                   or len(p["metadata"]) > 7
                                   or any(not isinstance(k, str) or not isinstance(v, str)
                                          or len(k) > 16 or len(v) > 120
                                          for k, v in p["metadata"].items()) for p in metadata)):
                        continue
                    self.catalogs[path.stem] = row
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                continue
        for attribute, parser in (("x65", decode_catalog), ("clip", import_bundle),
                                  ("ddt_codes", decode_index)):
            try:
                setattr(self, attribute, parser(self.read(self.folder / (attribute + ".json"))))
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                continue

    @staticmethod
    def read(path):
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Definicja musi mieć do 4 MiB")
        return raw.decode("utf-8")

    def import_file(self, raw):
        if raw.lstrip().startswith((b"{", b"\xef\xbb\xbf{")):
            text = raw.decode("utf-8-sig")
            root = decode_session(text)
            if root.get("platform") == "X65":
                field, data = "x65", decode_catalog(text)
            elif root.get("code_domain") == "ddt_raw_decimal":
                field, data = "ddt_codes", decode_index(text)
            else:
                field, data = "clip", import_bundle(text)
            if self.folder:
                write_atomic(self.folder / (field + ".json"), text)
            setattr(self, field, data)
            return True
        return self.add(raw)

    def describe(self, report=None, synthetic=False):
        result = [catalog_text(), recorded_modules_text(),
                  f"Profile XML w urządzeniu: {len(self.catalogs)} • nazw: {self.count}"]
        expanded = [c for c in self.catalogs.values() if c.get("schema") == 2]
        result.append(f"Profile z metadanymi: {len(expanded)} • parametrów: "
                      f"{sum(len(c.get('parameters', [])) for c in expanded)}")
        result.append("Metadane offline — nie potwierdzają zgodności z ECU ani wyniku pomiaru.")
        for catalog in expanded[:8]:
            rows = catalog.get("parameters", [])
            result.append("DDT • " + catalog["sha256"][:8] + "\n" + "\n".join(
                str(row.get("name", "")) + " • " + ", ".join(
                    str(k) + "=" + str(v) for k, v in row.get("metadata", {}).items())
                for row in rows[:12] if isinstance(row, dict)))
        if self.x65 is not None:
            result.append(link_text(report, self.x65, synthetic))
        if self.ddt_codes is not None:
            result.append(index_text(self.ddt_codes, "", report, self.x65, synthetic))
        if self.clip is not None:
            labels = candidate_faults(self.clip, report, synthetic)
            result.append("CLIP ABS • lokalny pakiet kandydatów DF"
                          + ("\n" + "\n".join(f"{r['code']} • {r['label']}" for r in labels)
                             if labels else "\nBrak jednoznacznego powiązania z zapisanym raportem."))
        return "\n\n".join(result)

    def add(self, raw):
        catalog = import_ddt(raw)
        digest = catalog["sha256"]
        if digest in self.catalogs:
            if self.catalogs[digest].get("schema") == 2:
                return False
            # Reimport upgrades legacy name-only profiles without consuming a slot.
            if self.folder:
                write_atomic(self.folder / (digest + ".json"), json.dumps(catalog, ensure_ascii=False))
            self.catalogs[digest] = catalog
            return True
        if len(self.catalogs) >= self.max_profiles:
            raise ValueError("Osiągnięto limit definicji")
        if sum(len(c["names"]) for c in self.catalogs.values()) + len(catalog["names"]) > self.max_names:
            raise ValueError("Osiągnięto limit nazw")
        if self.folder:
            write_atomic(self.folder / (digest + ".json"), json.dumps(catalog, ensure_ascii=False))
        self.catalogs[digest] = catalog
        return True

    def search(self, query="", limit=100):
        needle = query.strip().casefold()
        result = []
        for digest, catalog in tuple(self.catalogs.items()):
            for name in catalog["names"]:
                if needle in name.casefold():
                    result.append((name, digest))
                    if len(result) >= limit:
                        return result
        return result

    def search_parameters(self, query="", limit=100):
        needle = query.strip().casefold()
        limit = max(0, min(100, limit))
        result = []
        for digest, catalog in self.catalogs.items():
            for row in catalog.get("parameters", []):
                if needle in row["name"].casefold() and len(result) < limit:
                    result.append((row["name"], digest, row["metadata"]))
                if len(result) >= limit:
                    return result
        return result

    @property
    def count(self):
        return sum(len(c["names"]) for c in self.catalogs.values())
