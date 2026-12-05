import tempfile
import unittest
from pathlib import Path
import zipfile
import struct
from tools.clio_clip_recover import recover, CENTRAL, EOCD, NAMES

class RecoverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.zip = self.root/"clip.zip"
        self.dest = self.root/"out"
        self.payload = {name:b"ISc("+bytes(range(256))*100+i.encode()
                        for name,i in zip(NAMES,("a","b","c"))}

    def fixture(self, method=zipfile.ZIP_DEFLATED, duplicate=False):
        with zipfile.ZipFile(self.zip,"w",compression=method) as z:
            for name,data in self.payload.items():
                z.writestr("installer/"+name,data)
            z.writestr("../unrelated.txt",b"ignored")
            if duplicate:
                z.writestr("other/data1.cab",self.payload["data1.cab"])

    def split(self):
        raw = bytearray(self.zip.read_bytes())
        eocd = len(raw)-EOCD.size
        fields = list(EOCD.unpack_from(raw,eocd))
        central = fields[6]
        cut = 100
        self.assertGreater(central,cut)
        pos = central
        for _ in range(fields[4]):
            entry = list(CENTRAL.unpack_from(raw,pos))
            if entry[-1] >= cut:
                entry[13] = 1
                entry[-1] -= cut
            CENTRAL.pack_into(raw,pos,*entry)
            pos += CENTRAL.size + entry[10]+entry[11]+entry[12]
        fields[1] = fields[2] = 1
        fields[6] -= cut
        EOCD.pack_into(raw,eocd,*fields)
        self.zip.with_suffix(".z01").write_bytes(raw[:cut])
        self.zip.write_bytes(raw[cut:])

    def test_deflated(self):
        self.fixture()
        result = recover(self.zip,self.dest,strict=False)
        self.assertTrue(result["cab_recovered"])
        self.assertFalse(result["installshield_extracted"])
        self.assertEqual(set(p.name for p in self.dest.iterdir()),set(NAMES))
        for name,data in self.payload.items():
            self.assertEqual((self.dest/name).read_bytes(),data)
    def test_split_member(self):
        self.fixture(zipfile.ZIP_STORED)
        self.split()
        result = recover(self.zip,self.dest,strict=False)
        self.assertEqual(result["volumes"],2)
        for name,data in self.payload.items():
            self.assertEqual((self.dest/name).read_bytes(),data)
    def test_missing_volume(self):
        self.fixture()
        self.split()
        self.zip.with_suffix(".z01").unlink()
        with self.assertRaises(ValueError):
            recover(self.zip,self.dest,strict=False)
        self.assertFalse(self.dest.exists())
    def test_corrupt_data(self):
        self.fixture(zipfile.ZIP_STORED)
        raw = bytearray(self.zip.read_bytes())
        raw[100] ^= 1
        self.zip.write_bytes(raw)
        with self.assertRaises(ValueError):
            recover(self.zip,self.dest,strict=False)
        self.assertFalse(self.dest.exists())
    def test_duplicate(self):
        self.fixture(duplicate=True)
        with self.assertRaises(ValueError):
            recover(self.zip,self.dest,strict=False)
        self.assertFalse(self.dest.exists())
    def test_manifest(self):
        self.fixture()
        with self.assertRaises(ValueError):
            recover(self.zip,self.dest)
        self.assertFalse(self.dest.exists())
    def test_no_overwrite(self):
        self.fixture()
        self.dest.mkdir()
        (self.dest/"keep").write_text("keep")
        with self.assertRaises(ValueError):
            recover(self.zip,self.dest,strict=False)
        self.assertEqual((self.dest/"keep").read_text(),"keep")
