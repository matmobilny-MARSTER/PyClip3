import io
from pathlib import Path
import struct
import tarfile
import tempfile
import unittest
import zipfile

from tools.check_elf_pages import compatible, libraries

def elf(alignment, offset=0, address=0, machine=183):
    ident = b"\x7fELF\x02\x01\x01" + bytes(9)
    header = struct.pack("<16sHHIQQQIHHHHHH", ident, 3, machine, 1, 0, 64, 0, 0, 64, 56, 1, 0, 0, 0)
    segment = struct.pack("<IIQQQQQQ", 1, 5, offset, address, 0, 0, 0, alignment)
    return header + segment

class AlignmentTests(unittest.TestCase):
    def test_16k(self):
        self.assertTrue(compatible(elf(16384)))
    def test_4k(self):
        self.assertFalse(compatible(elf(4096)))
    def test_64k(self):
        self.assertTrue(compatible(elf(65536)))
    def test_incongruent(self):
        self.assertFalse(compatible(elf(16384, offset=4096)))
    def test_invalid_alignment(self):
        self.assertFalse(compatible(elf(24576)))
    def test_wrong_machine(self):
        with self.assertRaises(ValueError):
            compatible(elf(16384, machine=62))
    def test_truncated(self):
        with self.assertRaises(ValueError):
            compatible(elf(16384)[:-1])


class ArchiveTests(unittest.TestCase):
    def make_apk(self, entries):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        path = Path(root.name) / "sample.apk"
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in entries.items():
                archive.writestr(name, data)
        return path

    def bundle(self, entries):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            for name, data in entries.items():
                member = tarfile.TarInfo(name)
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))
        return buffer.getvalue()

    def test_direct_and_nested_libraries(self):
        apk = self.make_apk({
            "lib/arm64-v8a/libmain.so": elf(16384),
            "lib/arm64-v8a/libpybundle.so": self.bundle({
                "modules/valid.so": elf(16384),
                "modules/legacy.so": elf(4096),
                "modules/readme.txt": b"not a library",
            }),
            "lib/armeabi-v7a/ignored.so": b"ignored",
        })
        result = {name: compatible(data) for name, data in libraries(apk)}
        self.assertEqual(result, {
            "lib/arm64-v8a/libmain.so": True,
            "lib/arm64-v8a/libpybundle.so:modules/valid.so": True,
            "lib/arm64-v8a/libpybundle.so:modules/legacy.so": False,
        })

    def test_no_arm64_libraries(self):
        apk = self.make_apk({"assets/readme.txt": b"empty"})
        self.assertEqual(list(libraries(apk)), [])

    def test_invalid_bundle(self):
        apk = self.make_apk({"lib/arm64-v8a/libpybundle.so": b"invalid archive"})
        with self.assertRaises(tarfile.TarError):
            list(libraries(apk))


if __name__ == "__main__":
    unittest.main()
