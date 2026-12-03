#!/usr/bin/env python3
"""Check ARM64 ELF alignment in an APK, including Python-for-Android bundles."""
import argparse
import io
import struct
import tarfile
import zipfile

PAGE = 16384
LIMIT = 128 * 1024 * 1024

def compatible(data):
    if data[:6] != b"\x7fELF\x02\x01":
        raise ValueError("not little-endian ELF64")
    h = struct.unpack_from("<16sHHIQQQIHHHHHH", data)
    if h[2] != 183:
        raise ValueError("not AArch64")
    off, size, count = h[5], h[9], h[10]
    if size < 56 or off + size * count > len(data):
        raise ValueError("invalid program headers")
    loads = []
    for i in range(count):
        p = struct.unpack_from("<IIQQQQQQ", data, off + i * size)
        if p[0] == 1:
            loads.append((p[2], p[3], p[7]))
    return bool(loads) and all(a >= PAGE and a & (a - 1) == 0
                              and (o-v) % PAGE == 0 for o,v,a in loads)

def libraries(apk):
    with zipfile.ZipFile(apk) as z:
        for info in z.infolist():
            name = info.filename
            if not name.startswith("lib/arm64-v8a/") or not name.endswith(".so"):
                continue
            if info.file_size > LIMIT:
                raise ValueError("oversized member: " + name)
            data = z.read(info)
            if data.startswith(b"\x7fELF"):
                yield name, data
                continue
            with tarfile.open(fileobj=io.BytesIO(data), mode="r|*") as t:
                total = 0
                for m in t:
                    total += m.size
                    if total > LIMIT:
                        raise ValueError("oversized bundle: " + name)
                    if m.isfile() and m.name.endswith(".so"):
                        with t.extractfile(m) as f:
                            yield name + ":" + m.name, f.read()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk")
    args = parser.parse_args()
    count = failures = 0
    try:
        for name, data in libraries(args.apk):
            count += 1
            try:
                ok = compatible(data)
            except (ValueError, struct.error):
                ok = False
            failures += not ok
            print(("PASS " if ok else "FAIL ") + name)
    except (ValueError, OSError, tarfile.TarError, zipfile.BadZipFile) as exc:
        print("ERROR:", exc)
        return 1
    print(f"ARM64 ELF: {count}; incompatible: {failures}")
    return int(not count or bool(failures))

if __name__ == "__main__":
    raise SystemExit(main())
