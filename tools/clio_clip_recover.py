"""Recover only CLIP InstallShield CAB/HDR members from a local split ZIP.

No installer execution, network access, vehicle access, or general archive extraction.
Supports standard (non-ZIP64), unencrypted, stored/deflated split ZIP members.
"""
import argparse
import bisect
import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile
import zlib

NAMES = ("data1.cab", "data1.hdr", "data2.cab")
EXPECTED = {
    "data1.cab": (9238156, 0x64dcc42c),
    "data1.hdr": (2959631, 0xb6eca7e9),
    "data2.cab": (988464318, 0x3785da89),
}
EOCD = struct.Struct("<4s4H2IH")
CENTRAL = struct.Struct("<4s6H3I5H2I")
LOCAL = struct.Struct("<4s5H3I2H")
CHUNK = 1024 * 1024
MAX_MEMBER = 2 * 1024**3
MAX_CENTRAL = 64 * 1024**2
MAX_DISKS = 100

class SplitReader:
    def __init__(self, paths):
        self.paths = paths
        self.starts = [0]
        for path in paths:
            if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
                raise ValueError("Missing or invalid ZIP volume: " + path.name)
            self.starts.append(self.starts[-1] + path.stat().st_size)

    def address(self, disk, offset):
        if not 0 <= disk < len(self.paths) or not 0 <= offset < self.starts[disk+1]-self.starts[disk]:
            raise ValueError("Invalid disk-relative offset")
        return self.starts[disk] + offset

    def chunks(self, position, size):
        if position < 0 or size < 0 or position + size > self.starts[-1]:
            raise ValueError("Read outside split ZIP")
        while size:
            disk = bisect.bisect_right(self.starts, position)-1
            amount = min(size, self.starts[disk+1]-position)
            with self.paths[disk].open("rb") as f:
                f.seek(position-self.starts[disk])
                while amount:
                    block = f.read(min(CHUNK, amount))
                    if not block:
                        raise ValueError("Truncated ZIP volume")
                    yield block
                    n = len(block)
                    amount -= n
                    size -= n
                    position += n

    def read(self, position, size):
        return b"".join(self.chunks(position, size))

def locate(final):
    final = Path(final)
    if final.suffix.lower() != ".zip" or final.is_symlink() or not final.is_file():
        raise ValueError("Expected the final .zip volume")
    length = final.stat().st_size
    with final.open("rb") as f:
        f.seek(max(0, length-65557))
        tail = f.read()
    end = len(tail)
    eocd = None
    while True:
        p = tail.rfind(b"PK\x05\x06", 0, end)
        if p < 0:
            break
        if p + EOCD.size <= len(tail):
            candidate = EOCD.unpack_from(tail,p)
            if p + EOCD.size + candidate[-1] == len(tail):
                eocd = candidate
                break
        end = p
    if eocd is None:
        raise ValueError("EOCD not found")
    _, disk, cd_disk, count_disk, count, cd_size, cd_offset, _ = eocd
    if (disk >= MAX_DISKS or cd_disk > disk or count in (0,65535)
            or count_disk > count or cd_size > MAX_CENTRAL or cd_offset == 0xffffffff):
        raise ValueError("Unsupported or invalid ZIP layout (ZIP64 not supported)")
    paths = [final.with_suffix(f".z{i:02d}") for i in range(1,disk+1)] + [final]
    reader = SplitReader(paths)
    central = reader.address(cd_disk,cd_offset)
    eocd_absolute = reader.starts[-1]-len(tail)+p
    if central + cd_size != eocd_absolute:
        raise ValueError("Central directory boundary mismatch")
    return reader, central, cd_size, count

def members(reader, central, cd_size, count, strict=True):
    data = reader.read(central, cd_size)
    found = {}
    p = 0
    for _ in range(count):
        if p + CENTRAL.size > len(data):
            raise ValueError("Truncated central directory")
        fields = CENTRAL.unpack_from(data,p)
        sig, _, _, flags, method, _, _, crc, compressed, size, nlen, xlen, clen, disk, _, _, offset = fields
        if sig != b"PK\x01\x02":
            raise ValueError("Invalid central directory signature")
        start = p + CENTRAL.size
        p = start+nlen+xlen+clen
        if p > len(data):
            raise ValueError("Truncated central directory name")
        name = data[start:start+nlen]
        normalized = name.replace(b"\\",b"/")
        basename = normalized.rsplit(b"/",1)[-1].lower()
        if basename not in tuple(x.encode("ascii") for x in NAMES):
            continue
        key = basename.decode("ascii")
        if strict and normalized != b"CAN_CLIP_149_FULL/" + key.encode("ascii"):
            continue
        if key in found:
            raise ValueError("Duplicate CAB member: " + key)
        if (flags & ~0x080e or method not in (0,8) or not 4 <= size <= MAX_MEMBER
                or compressed > MAX_MEMBER or compressed == 0):
            raise ValueError("Unsupported CAB ZIP entry")
        found[key] = (name, flags, method, crc, compressed, size, disk, offset)
    if p != len(data) or set(found) != set(NAMES):
        raise ValueError("Central directory mismatch or incomplete CAB set")
    return found

def recover_member(reader, central, entry, output):
    name, flags, method, crc, compressed, size, disk, offset = entry
    pos = reader.address(disk,offset)
    sig, _, lflags, lmethod, _, _, lcrc, lcsize, lsize, nlen, xlen = LOCAL.unpack(
        reader.read(pos, LOCAL.size))
    if (sig != b"PK\x03\x04" or lflags != flags or lmethod != method
            or reader.read(pos+LOCAL.size,nlen) != name):
        raise ValueError("Local ZIP header mismatch")
    if not flags & 8 and (lcrc,lcsize,lsize) != (crc,compressed,size):
        raise ValueError("Local ZIP sizes or CRC mismatch")
    start = pos+LOCAL.size+nlen+xlen
    if start+compressed > central:
        raise ValueError("Member crosses central directory")
    total = check = 0
    digest = hashlib.sha256()
    decoder = zlib.decompressobj(-15) if method == 8 else None
    with output.open("xb") as f:
        def emit(block):
            nonlocal total, check
            total += len(block)
            if total > size:
                raise ValueError("Inflated size exceeds declaration")
            check = zlib.crc32(block,check)
            digest.update(block)
            f.write(block)
        for block in reader.chunks(start,compressed):
            if decoder is None:
                emit(block)
            else:
                pending = block
                while pending:
                    if decoder.eof:
                        raise ValueError("Unexpected trailing compressed bytes")
                    emit(decoder.decompress(pending,CHUNK))
                    if decoder.unused_data:
                        raise ValueError("Unexpected trailing compressed bytes")
                    pending = decoder.unconsumed_tail
        if decoder is not None and not decoder.eof:
            raise ValueError("Incomplete DEFLATE stream")
        if total != size or check != crc:
            raise ValueError("CAB size or CRC32 mismatch")
    with output.open("rb") as f:
        if f.read(4) != b"ISc(":
            raise ValueError("Invalid InstallShield signature")
    return {"size":total,"crc32":f"{check:08x}","sha256":digest.hexdigest()}

def recover(final, destination, strict=True):
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ValueError("Destination must not exist")
    reader, central, cd_size, count = locate(final)
    selected = members(reader, central, cd_size, count, strict)
    if strict:
        for name, entry in selected.items():
            if (entry[5],entry[3]) != EXPECTED[name]:
                raise ValueError("Member differs from audited CLIP 149 archive: "+name)
    if not destination.parent.is_dir():
        raise ValueError("Destination parent must exist")
    with tempfile.TemporaryDirectory(prefix=".clip-recover-", dir=destination.parent) as temp:
        staging = Path(temp)/"cab"
        staging.mkdir(mode=0o700)
        results = {name: recover_member(reader,central,selected[name],staging/name)
                   for name in NAMES}
        # Never deliberately overwrite an existing destination.
        if destination.exists() or destination.is_symlink():
            raise ValueError("Destination appeared during recovery")
        os.rename(staging,destination)
    return {"schema_version":1,"kind":"clip_cab_recovery","volumes":len(reader.paths),
            "files":results,"audited_manifest_checked":strict,"cab_recovered":True,
            "installshield_extracted":False,"vehicle_match":"unverified"}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip",help="Final ZIP volume of the audited CLIP 149 archive")
    parser.add_argument("destination",help="New private output directory")
    args = parser.parse_args()
    try:
        result = recover(args.zip,args.destination)
    except (OSError,ValueError,zlib.error,struct.error) as exc:
        parser.exit(1,f"Recovery failed: {exc}\n")
    print(json.dumps(result,indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
