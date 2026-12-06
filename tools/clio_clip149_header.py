"""Bounded, offline reader for the specifically audited CLIP 149 header.

Only five known members are decoded in memory. No installer is executed,
no configuration data is exported, and no diagnostic traffic is generated.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import xml.etree.ElementTree as ET
import zlib
from tools.clio_clip_link import exact_topology_links

EXPECTED = {
    "data1.cab": (9238156, "b23c32ef40057686c0f2b1653df11da8e1eee2622a27d49b3e9ac133d9a9d0e1"),
    "data1.hdr": (2959631, "263290b0c131436e96121e4fe2a71428add8ab4792f2958c0aef7bf88b6cf4e1"),
    "data2.cab": (988464318, "d7a795ae3df3e18da8ffb910fde45947554be677278122e0d6d136ce6121fecf"),
}
TARGETS = (
    "UCHX65P2.INI", "UCHX65P3.INI",
    "Tcom_DataInj-K4M_X65-D4D_X76.xml", "configInjK4MX65D4DX76.xml",
    "TCOM_067.Xml",
)
UCES_SIZE = 1470483
UCES_SHA256 = "c6a7045afa1984ceaff9eed0b1602c02e1879711345f10fb00b3a450a221a3ff"
MAX_MEMBER = 16 * 1024**2
RECORD_BYTES = 87

def verified_files(folder):
    folder = Path(folder)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Invalid source directory")
    for name, (size, digest) in EXPECTED.items():
        path = folder / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
            raise ValueError("Unexpected audited source size: " + name)
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("Unexpected audited source hash: " + name)
    return folder

def header_index(raw, include_uces=False):
    if len(raw) < 20:
        raise ValueError("Short header")
    sig, version, _, desc, desc_size = struct.unpack_from("<5I", raw)
    if sig != 0x28635349 or version != 0x02000640 or not 20 <= desc <= len(raw)-48:
        raise ValueError("Unsupported audited header")
    offset, _, size, size2, dirs, _, _, count, offset2 = struct.unpack_from("<9I", raw, desc+12)
    base = desc + offset
    start = base + offset2
    end = base + size
    if (desc_size != offset or size != size2 or not 1 <= dirs <= 4096
            or not 1 <= count <= 100000 or offset2 != dirs*4
            or not desc < base < start <= end <= len(raw)
            or start+count*RECORD_BYTES > end):
        raise ValueError("Invalid descriptor bounds")
    strings = start+count*RECORD_BYTES
    def read_name(relative):
        p = base+relative
        if not strings <= p < end:
            raise ValueError("Name outside string table")
        stop = raw.find(b"\0",p,min(p+1024,end))
        if stop < 0:
            raise ValueError("Unterminated name")
        return raw[p:stop].decode("cp1252", errors="replace")
    directory_names = [read_name(struct.unpack_from("<I",raw,base+i*4)[0]) for i in range(dirs)]
    selected = {}
    unnamed = 0
    for i in range(count):
        p = start+i*RECORD_BYTES
        flags, expanded, compressed, position = struct.unpack_from("<HQQQ",raw,p)
        name_offset, directory = struct.unpack_from("<IH",raw,p+58)
        volume = struct.unpack_from("<H",raw,p+85)[0]
        if directory >= dirs:
            raise ValueError("Invalid directory index")
        if name_offset == 0:
            if not flags & 8:
                raise ValueError("Unnamed active record")
            unnamed += 1
            continue
        name = read_name(name_offset)
        if directory_names[directory] == "" and (name in TARGETS or (
                include_uces and name == "Uces.Xml" and expanded == UCES_SIZE)):
            if name in selected:
                raise ValueError("Duplicate selected member")
            selected[name] = dict(flags=flags,expanded=expanded,compressed=compressed,
                position=position,md5=raw[p+26:p+42].hex(),volume=volume)
    return {"directories":dirs,"records":count,"unnamed_records":unnamed,"selected":selected}

def decode_member(payload, row):
    expected = row["expanded"]
    if (row["flags"] != 4 or not 1 <= expected <= MAX_MEMBER
            or not 2 <= row["compressed"] <= MAX_MEMBER or len(payload) != row["compressed"]):
        raise ValueError("Unsupported member encoding or length")
    output = bytearray()
    position = 0
    while position < len(payload):
        if len(payload)-position < 2:
            raise ValueError("Short chunk header")
        length = int.from_bytes(payload[position:position+2],"little")
        position += 2
        if length == 0 or position+length > len(payload):
            raise ValueError("Invalid chunk bounds")
        decoder = zlib.decompressobj(-15)
        block = decoder.decompress(payload[position:position+length],expected-len(output)+1)
        if not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
            raise ValueError("Invalid DEFLATE chunk")
        output.extend(block)
        if len(output) > expected:
            raise ValueError("Decoded member exceeds expected size")
        position += length
    if len(output) != expected or hashlib.md5(output).hexdigest() != row["md5"]:
        raise ValueError("Member size or MD5 mismatch")
    return bytes(output)

def xml_tree(payload):
    clean = payload.replace(b"\0",b"").upper()
    if b"<!DOCTYPE" in clean or b"<!ENTITY" in clean:
        raise ValueError("XML declarations not accepted")
    return ET.fromstring(payload)

def topology(payload):
    tree = xml_tree(payload)
    if (tree.tag != "Vehicle" or tree.get("TCOM") != "67"
            or tree.get("vehTypeCode") != "X65"):
        raise ValueError("TCOM 067 does not explicitly identify X65")
    groups = list(tree.iter("EcuKind"))
    refs = list(tree.iter("EcuRef"))
    documents = {n.get("doc") for n in refs if n.get("doc")}
    return {"platform":"X65","tcom":67,"ecu_groups":len(groups),
            "ecu_references":len(refs),"unique_document_references":len(documents),
            "vehicle_equipment_confirmed":False,"document_contents_mapped":False}

def audit(folder):
    folder = verified_files(folder)
    index = header_index((folder/"data1.hdr").read_bytes(), include_uces=True)
    if set(index["selected"]) != set(TARGETS) | {"Uces.Xml"}:
        raise ValueError("Incomplete selected member set")
    result = {}
    summary = None
    tcom = uces = None
    for name,row in index["selected"].items():
        if row["volume"] not in (1,2) or not 2 <= row["compressed"] <= MAX_MEMBER:
            raise ValueError("Invalid selected member location")
        file = folder/f"data{row['volume']}.cab"
        if row["position"]+row["compressed"] > file.stat().st_size:
            raise ValueError("Member outside source volume")
        with file.open("rb") as f:
            f.seek(row["position"])
            payload = decode_member(f.read(row["compressed"]),row)
        status = "bytes_verified"
        if name.lower().endswith(".xml"):
            xml_tree(payload)
            status = "xml_verified"
        if name == "TCOM_067.Xml":
            summary = topology(payload)
            tcom = payload
        if name == "Uces.Xml":
            if hashlib.sha256(payload).hexdigest() != UCES_SHA256:
                raise ValueError("Unexpected Uces.Xml variant")
            uces = payload
        result[name] = {"size":len(payload),"md5_verified":True,"status":status}
    return {"schema_version":1,"kind":"clip149_x65_topology_audit",
            "header_records":index["records"],"header_directories":index["directories"],
            "unnamed_records":index["unnamed_records"],
            "files":result,"topology":summary,"catalogue_links":exact_topology_links(tcom, uces),"read_only":True}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",help="Private directory containing the audited CAB/HDR files")
    args = parser.parse_args()
    try:
        result = audit(args.folder)
    except (OSError,ValueError,ET.ParseError,zlib.error,struct.error) as exc:
        parser.exit(1,f"Audit failed: {exc}\n")
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
