"""Local definition discovery; metadata is never executed as ECU commands."""
import hashlib
import xml.etree.ElementTree as ET

MAX_BYTES = 4 * 1024 * 1024
MAX_NAMES = 2000

def local(tag):
    return tag.rsplit("}", 1)[-1]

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
            "names": sorted(names, key=str.casefold)}

def suggestions(catalog, query):
    needle = query.strip().casefold()
    return [name for name in catalog.get("names", []) if needle in name.casefold()][:100]

class DefinitionLibrary:
    """Bounded multi-profile catalogue, deduplicated by source hash."""
    def __init__(self):
        self.catalogs = {}
        self.max_profiles = 128
        self.max_names = 50000

    def add(self, raw):
        catalog = import_ddt(raw)
        digest = catalog["sha256"]
        if digest in self.catalogs:
            return False
        if len(self.catalogs) >= self.max_profiles:
            raise ValueError("Osiągnięto limit definicji")
        if sum(len(c["names"]) for c in self.catalogs.values()) + len(catalog["names"]) > self.max_names:
            raise ValueError("Osiągnięto limit nazw")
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

    @property
    def count(self):
        return sum(len(c["names"]) for c in self.catalogs.values())
