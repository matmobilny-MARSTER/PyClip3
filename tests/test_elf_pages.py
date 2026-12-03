import struct
import unittest

from tools.check_elf_pages import compatible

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

if __name__ == "__main__":
    unittest.main()
