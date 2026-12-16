"""Private, read-only catalogue of DDT parameters, requests and factory DTCs."""
import argparse
from contextlib import closing
from decimal import Decimal, DecimalException
import gzip
import json
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import ZipFile

from tools.clio_db_catalog import MAX_XML, identification_key, is_x65, read_xml, tag, target_path
from tools.clio_ddt_scale import scale_definition, scale_integer
from tools.elm_console import payload_bytes, response_lines

VERSION = 2
APP_ID = 0x4D4F4244
MAX_INDEX = 24 * 1024 * 1024
HEX = re.compile(r"(?:[0-9A-Fa-f]{2}){1,512}")
TABLES = {
    "profiles": "digest TEXT PRIMARY KEY, label TEXT",
    "parameters": "profile TEXT, name TEXT, needle TEXT, layout TEXT",
    "requests": "profile TEXT, name TEXT, needle TEXT, command TEXT, reply TEXT, "
                "minimum INTEGER, fields TEXT, ordinal INTEGER",
    "faults": "profile TEXT, code TEXT, name TEXT, needle TEXT, domain TEXT",
    "identities": "profile TEXT, identity TEXT",
}
ADDRESSES = "profile TEXT, address TEXT, PRIMARY KEY (profile, address)"
SCALE_KEYS = {"Step", "Offset", "DivideBy", "Unit", "Format"}


def child(node, name):
    return next((element for element in node if tag(element) == name), None)


def text(node, name):
    element = child(node, name)
    return (element.text or "").strip() if element is not None else ""


def hexadecimal(value):
    compact = "".join(value.split())
    return compact.upper() if HEX.fullmatch(compact) else ""


def layout(data):
    bits = child(data, "bits")
    width = bits if bits is not None else child(data, "bytes")
    if width is None:
        return None
    attrs = {key.casefold(): value for key, value in width.attrib.items()}
    try:
        width_text = attrs.get("count", "").strip()
        if not width_text:
            count = 8
        elif bits is not None:
            count = int(width_text)
        else:
            width_bytes = Decimal(width_text.replace(",", "."))
            if not width_bytes.is_finite() or not 0 < width_bytes <= 8192:
                return None
            count = int(width_bytes * 8)
        if not 1 <= count <= 65536:
            return None
        result = {"bits": count, "signed": attrs.get("signed") == "1",
                  "ascii": attrs.get("ascii") == "1"}
        scaled, options = child(width, "scaled"), child(width, "list")
        if scaled is not None:
            result["scale"] = {key: value for key, value in scaled.attrib.items() if key in SCALE_KEYS}
            scale_definition(result["scale"])
        if options is not None:
            choices = {}
            for item in options:
                if tag(item) != "item":
                    continue
                value, label = str(int(item.attrib["Value"], 10)), item.attrib["Text"]
                if value in choices and choices[value] != label:
                    return None
                choices[value] = label
            result["options"] = choices
        return result
    except (DecimalException, ValueError, KeyError, TypeError):
        return None


def request_row(request, default_endian):
    sent, received = child(request, "sent"), child(request, "received")
    if sent is None or received is None:
        return "", "", 0, []
    raw = hexadecimal(text(sent, "sentbytes"))
    explicit = text(received, "replybytes")
    prefix = hexadecimal(explicit)
    # Plans infer only positive responses for read-by-local-ID and
    # read-by-identifier. Variable request bytes and shifted payloads need
    # independent qualification before being accepted by the decoder.
    if (re.fullmatch(r"21[0-9A-F]{2}|22[0-9A-F]{4}", raw)
            and not any(tag(item) == "dataitem" for item in sent)
            and child(received, "shiftbytescount") is None):
        expected = ("61" if raw.startswith("21") else "62") + raw[2:]
        # DDT ReplyBytes may contain a complete simulation sample. Only the
        # service and identifier can be required in a recorded response.
        if not explicit or prefix.startswith(expected):
            prefix = expected
        else:
            prefix = ""
    else:
        prefix = ""
    try:
        minimum = int(received.get("MinBytes", "0"))
        if not 0 <= minimum <= 512:
            prefix = ""
    except ValueError:
        prefix, minimum = "", 0
    fields = []
    for item in received:
        if tag(item) != "dataitem":
            continue
        endian = item.get("Endian", default_endian)
        try:
            byte = int(item.attrib["FirstByte"]) - 1
            offset = int(item.get("BitOffset", "0"))
            if 0 <= byte < 512 and 0 <= offset < 8 and endian in ("Big", "Little"):
                fields.append([item.attrib["Name"], byte, offset, endian])
        except (ValueError, KeyError):
            continue
    return raw, prefix, minimum, fields


def index_document(db, digest, label, document, target):
    db.execute("INSERT INTO profiles VALUES (?, ?)", (digest, label))
    target_keys = {key for node in target.iter() if tag(node) == "autoident"
                   if (key := identification_key(node.attrib))}
    for node in document.iter():
        kind = tag(node)
        name = node.get("Name", "")
        if kind == "data":
            db.execute("INSERT INTO parameters VALUES (?, ?, ?, ?)",
                       (digest, name, name.casefold(), json.dumps(layout(node), ensure_ascii=False)))
        elif kind == "device" and (code := node.get("DTC", "").strip()):
            db.execute("INSERT INTO faults VALUES (?, ?, ?, ?, 'DDT')",
                       (digest, code, name, (code + " " + name).casefold()))
        elif kind == "autoident":
            key = identification_key(node.attrib)
            db.execute("INSERT INTO identities VALUES (?, ?)",
                       (digest, key if key in target_keys else None))
        elif kind == "requests":
            for ordinal, request in enumerate(element for element in node if tag(element) == "request"):
                name = request.get("Name", "")
                command, prefix, minimum, fields = request_row(request, node.get("Endian", ""))
                db.execute("INSERT INTO requests VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                           (digest, name, (command + " " + name).casefold(), command,
                            prefix, minimum, json.dumps(fields, ensure_ascii=False), ordinal))


def function_address(node):
    try:
        address = int(node.get("Address", ""), 10)
        return f"{address:02X}" if 1 <= address <= 255 else None
    except ValueError:
        return None


def build_zip_index(source, destination):
    """Import a local DDT ZIP with eculist.xml, wherever its ecus folder is nested."""
    with ZipFile(source) as archive, TemporaryDirectory() as work:
        root = Path(work)
        entries = archive.infolist()
        if len(entries) > 40000:
            raise ValueError("Archiwum ma zbyt wiele plików")
        matches = [item for item in entries if item.filename.rsplit("/", 1)[-1].lower() == "eculist.xml"]
        if len(matches) != 1:
            raise ValueError("Archiwum musi zawierać jeden plik eculist.xml")
        index_entry = matches[0]
        prefix = index_entry.filename[:-len("eculist.xml")]
        index = root / "eculist.xml"
        copy_xml(archive, index_entry, index)
        tree, _ = read_xml(index)
        targets = {target_path(root, index, node.get("href"))
                   for node in tree.iter() if tag(node) == "target" and is_x65(node)}
        remaining = 128 * 1024 * 1024
        for target in sorted(targets):
            name = prefix + target.relative_to(root).as_posix()
            try:
                entry = archive.getinfo(name)
            except KeyError as exc:
                raise ValueError(f"W archiwum brakuje definicji {target.name}") from exc
            remaining -= entry.file_size
            if remaining < 0:
                raise ValueError("Definicje X65 przekraczają 128 MiB")
            copy_xml(archive, entry, target)
        return build_index(root, index, destination)


def copy_xml(archive, entry, path):
    if entry.file_size > MAX_XML:
        raise ValueError(f"Plik XML przekracza limit: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file, archive.open(entry) as contents:
        file.write(contents.read(MAX_XML + 1))

def build_index(root, source, destination, clip_faults=()):
    root, source, destination = Path(root).resolve(), Path(source).resolve(), Path(destination)
    if not source.is_relative_to(root):
        raise ValueError("Indeks XML poza katalogiem DDT")
    catalog, _ = read_xml(source)
    with destination.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(destination)) as db, db:
            db.execute(f"PRAGMA application_id = {APP_ID}")
            db.execute(f"PRAGMA user_version = {VERSION}")
            for table, columns in TABLES.items():
                db.execute(f"CREATE TABLE {table} ({columns})")
            db.execute(f"CREATE TABLE addresses ({ADDRESSES})")
            addresses = {target: function_address(function)
                         for function in catalog.iter() if tag(function) == "function"
                         for target in function if tag(target) == "target"}
            seen = set()
            for node in catalog.iter():
                if tag(node) != "target" or not is_x65(node):
                    continue
                path = target_path(root, source, node.get("href"))
                document, digest = read_xml(path)
                if digest not in seen:
                    index_document(db, digest, path.stem, document, node)
                    seen.add(digest)
                else:
                    # An identical XML may be listed under several targets.
                    keys = {identification_key(item.attrib) for item in document.iter()
                            if tag(item) == "autoident"}
                    db.executemany("INSERT INTO identities VALUES (?, ?)",
                                   ((digest, key) for item in node.iter() if tag(item) == "autoident"
                                    if (key := identification_key(item.attrib)) and key in keys))
                if address := addresses.get(node):
                    db.execute("INSERT OR IGNORE INTO addresses VALUES (?, ?)", (digest, address))
            if not seen:
                raise ValueError("Brak jawnych definicji X65")
            for profile, code, label in clip_faults:
                db.execute("INSERT INTO faults VALUES (?, ?, ?, ?, 'CLIP')",
                           (profile, code, label, (code + " " + label).casefold()))
            for table, columns in (
                ("parameters", "profile, name"), ("requests", "profile, ordinal"),
                ("requests", "profile, command"), ("faults", "profile, code"),
                ("identities", "identity"),
            ):
                index_name = f"{table}_{columns.split(', ')[-1]}"
                db.execute(f"CREATE INDEX {index_name} ON {table} ({columns})")
            db.execute("ANALYZE")
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return DefinitionIndex(destination).counts()


def extract_value(payload, description, byte, offset, endian, prefix_size):
    bits = description["bits"]
    length = (offset + bits + 7) // 8
    if byte < prefix_size or byte + length > len(payload):
        raise ValueError("Pole nie mieści się w danych ramki")
    chunk = payload[byte:byte + length]
    if description["ascii"]:
        if offset or bits % 8:
            raise ValueError("Nieprawidłowe pole ASCII")
        return {"value": chunk.rstrip(b"\x00 ").decode("ascii"), "unit": None}
    if bits > 64:
        if offset or bits % 8 or description["signed"] or "scale" in description or "options" in description:
            raise ValueError("Nieobsługiwana szerokość pola")
        return {"value": chunk.hex(" ").upper(), "unit": None}
    if endian == "Little" and length > 1 and (offset or bits % 8):
        raise ValueError("Niezakwalifikowany wielobajtowy układ bitów Little Endian")
    shift = offset if endian == "Little" else length * 8 - offset - bits
    raw = (int.from_bytes(chunk, endian.lower()) >> shift) & ((1 << bits) - 1)
    if description["signed"] and raw & (1 << (bits - 1)):
        raw -= 1 << bits
    if "options" in description:
        return {"value": description["options"].get(str(raw)), "raw": raw, "unit": None}
    if "scale" in description:
        scaled = scale_integer(raw, description["scale"])
        return {"value": scaled["value"], "raw": raw, "unit": scaled["unit"]}
    return {"value": raw, "unit": None}


class DefinitionIndex:
    def __init__(self, path):
        self.path = Path(path)

    def connect(self, validate=False):
        db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
        try:
            db.execute("PRAGMA trusted_schema = OFF")
            if validate:
                app_id = db.execute("PRAGMA application_id").fetchone()[0]
                version = db.execute("PRAGMA user_version").fetchone()[0]
                schema = {name: (kind, sql) for name, kind, sql in db.execute(
                    "SELECT name, type, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
                if (app_id != APP_ID or version not in (1, VERSION)
                        or (version == VERSION and schema.get("addresses") !=
                            ("table", f"CREATE TABLE addresses ({ADDRESSES})"))
                        or any(schema.get(table) != ("table", f"CREATE TABLE {table} ({columns})")
                               for table, columns in TABLES.items())
                        or any(kind not in ("table", "index") for kind, _ in schema.values())
                        or db.execute("PRAGMA quick_check").fetchall() != [("ok",)]):
                    raise ValueError("Nieprawidłowy indeks MAT OBD2")
            return db
        except BaseException:
            db.close()
            raise

    def install(self, source):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=self.path.parent, delete=False) as pending:
            temp = Path(pending.name)
            try:
                with gzip.GzipFile(fileobj=source) as archive:
                    shutil.copyfileobj(_BoundedReader(archive), pending)
                pending.flush()
                candidate = DefinitionIndex(temp)
                with closing(candidate.connect(validate=True)):
                    pass
                counts = candidate.counts()
                if not counts["profiles"] or not counts["parameters"] or not counts["requests"]:
                    raise ValueError("Indeks nie zawiera definicji z parametrami i żądaniami")
                temp.replace(self.path)
                return counts
            finally:
                temp.unlink(missing_ok=True)

    def install_ddt_zip(self, source):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=self.path.parent) as work:
            pending = Path(work) / "index.sqlite"
            counts = build_zip_index(source, pending)
            if not counts["parameters"] or not counts["requests"]:
                raise ValueError("Brak parametrów lub żądań w definicjach X65")
            pending.replace(self.path)
            return counts

    def initialize(self, bundled):
        """Install the optional private index once, including upgrades from old app data."""
        bundled = Path(bundled)
        if not bundled.is_file():
            return
        if self.path.is_file():
            with closing(self.connect()) as db:
                if db.execute("PRAGMA user_version").fetchone()[0] >= VERSION:
                    return
        with bundled.open("rb") as source:
            self.install(source)

    def coverage(self):
        with closing(self.connect()) as db:
            layouts, variants = db.execute(
                "SELECT count(*), count(DISTINCT profile) FROM parameters WHERE layout <> 'null'"
            ).fetchone()
            readable = db.execute(
                "SELECT count(*) FROM requests WHERE reply <> '' AND fields <> '[]'"
            ).fetchone()[0]
        return layouts, variants, readable

    def counts(self):
        with closing(self.connect()) as db:
            return {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                    for table in TABLES}

    def profiles(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT digest, label FROM profiles ORDER BY label, digest").fetchall()

    def candidates(self, identity, address=None):
        key = identification_key(identity)
        if key is None:
            return []
        with closing(self.connect()) as db:
            if address is None:
                rows = db.execute("SELECT DISTINCT profile FROM identities WHERE identity = ? ORDER BY profile",
                                  (key,))
            elif db.execute("PRAGMA user_version").fetchone()[0] == VERSION:
                rows = db.execute("SELECT DISTINCT identities.profile FROM identities "
                                  "JOIN addresses USING(profile) WHERE identity = ? AND address = ? "
                                  "ORDER BY identities.profile", (key, address))
            else:
                return []
            return [row[0] for row in rows]

    def read_plans(self, profile, query=""):
        with closing(self.connect()) as db:
            rows = db.execute("SELECT command, min(name), min(fields) FROM (SELECT DISTINCT command, name, reply, "
                              "minimum, fields FROM requests WHERE profile = ? AND reply <> '' "
                              "AND fields <> '[]') GROUP BY command HAVING count(*) = 1 ORDER BY command",
                              (profile,)).fetchall()
        needle = query.strip().casefold()
        return [(command, name) for command, name, fields in rows
                if re.fullmatch(r"21[0-9A-F]{2}|22[0-9A-F]{4}", command)
                and (needle in (command + " " + name).casefold()
                     or any(needle in field[0].casefold() for field in json.loads(fields)))]

    def fault_labels(self, profile, code):
        with closing(self.connect()) as db:
            return db.execute("SELECT DISTINCT domain, name FROM faults WHERE profile = ? AND code = ? "
                              "ORDER BY domain, name", (profile, code)).fetchall()

    def search(self, table, query="", limit=60):
        columns = {"parameters": "name, label, layout", "requests": "name, label, command",
                   "faults": "code, name, domain, coalesce(label, profile)"}
        if table not in columns:
            raise ValueError("Nieobsługiwana kategoria wyszukiwania")
        with closing(self.connect()) as db:
            return db.execute(f"SELECT {columns[table]} FROM {table} LEFT JOIN profiles "
                              f"ON profile = digest WHERE instr(needle, ?) > 0 "
                              f"ORDER BY name COLLATE NOCASE LIMIT ?",
                              (query.strip().casefold(), max(0, min(100, limit)))).fetchall()

    def decode(self, profile, command, response, *, include_options=False):
        if len(command) > 40 or len(response) > 8192:
            raise ValueError("Ramka przekracza limit")
        command = hexadecimal(command)
        if not command:
            raise ValueError("Niepoprawne żądanie HEX")
        lines = response_lines(command, response)
        payload = payload_bytes(lines[0]) if len(lines) == 1 else None
        if not payload or len(payload) > 512:
            raise ValueError("Oczekiwano jednej kompletnej ramki HEX bez nagłówka")
        if payload[0] == 0x7F:
            if len(payload) == 3 and payload[1] == int(command[:2], 16):
                raise ValueError(f"Odpowiedź negatywna ECU • NRC {payload[2]:02X}")
            raise ValueError("Nieprawidłowa odpowiedź negatywna ECU")
        with closing(self.connect()) as db:
            plans = db.execute("SELECT DISTINCT reply, minimum, fields FROM requests "
                               "WHERE profile = ? AND command = ? AND reply <> ''",
                               (profile, command)).fetchall()
            if len(plans) != 1:
                raise ValueError("Brak jednoznacznego układu odpowiedzi dla wybranego wariantu")
            prefix, minimum, fields = plans[0]
            prefix = bytes.fromhex(prefix)
            if not payload.startswith(prefix) or len(payload) < max(minimum, len(prefix)):
                raise ValueError("Odpowiedź nie pasuje do żądania lub jest niepełna")
            fields = json.loads(fields)
            names = tuple(dict.fromkeys(field[0] for field in fields))
            layouts = {}
            for offset in range(0, len(names), 200):
                group = names[offset:offset + 200]
                placeholders = ", ".join("?" for _ in group)
                for name, row in db.execute("SELECT name, layout FROM parameters WHERE profile = ? "
                                            f"AND name IN ({placeholders})", (profile, *group)):
                    layouts[name] = None if name in layouts else json.loads(row)
        decoded = []
        for name, byte, offset, endian in fields:
            if (description := layouts.get(name)) is None:
                continue
            try:
                result = extract_value(payload, description, byte, offset, endian, len(prefix))
            except (ValueError, UnicodeError):
                continue
            if "options" in description:
                result["enumerated"] = True
            if include_options and "options" in description:
                result["options"] = description["options"]
            decoded.append({"name": name, **result})
        if not decoded:
            raise ValueError("Brak pól możliwych do odczytania z tej ramki")
        return decoded


class _BoundedReader:
    def __init__(self, stream):
        self.stream = stream
        self.remaining = MAX_INDEX

    def read(self, size):
        data = self.stream.read(min(size, self.remaining + 1))
        self.remaining -= len(data)
        if self.remaining < 0:
            raise ValueError("Rozpakowany indeks przekracza 24 MiB")
        return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root")
    parser.add_argument("source")
    parser.add_argument("destination")
    options = parser.parse_args()
    print(json.dumps(build_index(options.root, options.source, options.destination)))


if __name__ == "__main__":
    main()
