"""Fail-closed inventory check for the MAT OBD2 offline Android preview.
Inspect archive member names only; never execute or extract APK content.
"""
import argparse
import io
import tarfile
import zipfile

LIMIT = 128 * 1024 * 1024
MAX_MEMBERS = 20000
PRIVATE = "assets/private.tar"
RUNTIME = "lib/arm64-v8a/libpybundle.so"
APP_MODULES = frozenset("""
check_elf_pages clio_catalog_link clio_clip_bundle clio_clip_legacy
clio_clip_view clio_compare clio_db_catalog clio_ddt_scale clio_dtc_import
clio_dtc_source clio_dtc_view clio_fault_catalog clio_fault_history
clio_full_report clio_report clio_simulator clio_simulator_view
clio_storage clio_uch_inventory clio_units clio_view elm_capture elm_view
""".split())
REQUIRED = frozenset({"main.pyc", "demo/clio_session.json",
                     "profiles/clio_ii_2003_d4f.json"} |
                     {"tools/"+name+".pyc" for name in APP_MODULES})
ALLOWED = REQUIRED | {"sitecustomize.pyc", "p4a_env_vars.txt"}
DIRECTORIES = {"tools", "demo", "profiles"}
OEM_SUFFIXES = (".bqm", ".v01", ".cab", ".hdr", ".rar", ".7z")
FORBIDDEN = {"virtual_ecu", "virtual_session.py", "virtual_session.pyc"}


def normalized(name):
    if name.startswith("./"):
        name = name[2:]
    if not name or "\\" in name or name.startswith("/") or any(
            x in ("", ".", "..") for x in name.split("/")):
        raise ValueError("Unsafe member path")
    return name


def safe_name(name):
    parts = name.lower().split("/")
    if any(p in FORBIDDEN or p.endswith(OEM_SUFFIXES) for p in parts):
        raise ValueError("Excluded laboratory or OEM content")


def tar_inventory(data, private=False):
    found, seen, total = set(), set(), 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|*") as archive:
        for index, member in enumerate(archive):
            if index >= MAX_MEMBERS:
                raise ValueError("Too many archive members")
            name = normalized(member.name)
            safe_name(name)
            if name in seen:
                raise ValueError("Duplicate archive member")
            seen.add(name)
            if not (member.isfile() or member.isdir()):
                raise ValueError("Unexpected archive member type")
            total += member.size
            if total > LIMIT:
                raise ValueError("Expanded archive exceeds bound")
            if private:
                if member.isdir() and name not in DIRECTORIES:
                    raise ValueError("Unexpected application directory")
                if member.isfile() and name not in ALLOWED:
                    raise ValueError("Unexpected application file")
            if member.isfile():
                found.add(name)
    if private and not REQUIRED.issubset(found):
        raise ValueError("Missing required application files")
    if not found:
        raise ValueError("Empty archive")
    return len(found)


def inspect_apk(path):
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_MEMBERS:
            raise ValueError("Too many APK members")
        names = [i.filename for i in infos]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate APK member")
        for info in infos:
            safe_name(normalized(info.filename.rstrip("/")))
            if info.file_size > LIMIT:
                raise ValueError("Oversized APK member")
        if PRIVATE not in names or RUNTIME not in names:
            raise ValueError("Missing expected application/runtime archive")
        app = tar_inventory(archive.read(PRIVATE), private=True)
        runtime = tar_inventory(archive.read(RUNTIME))
        return {"apk_members": len(infos), "app_files": app,
                "runtime_files": runtime}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk")
    args = parser.parse_args()
    try:
        report = inspect_apk(args.apk)
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as exc:
        print("FAIL:", exc)
        return 1
    print("PASS offline APK archive inventory:", report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
