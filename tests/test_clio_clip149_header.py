import hashlib
import struct
import unittest
import zlib
from tools.clio_clip149_header import decode_member, topology, header_index

class HeaderTests(unittest.TestCase):
    def fixture(self):
        data = b'<Vehicle TCOM="67" vehTypeCode="X65"><EcuKind><EcuRef doc="fixture"/></EcuKind></Vehicle>'
        c = zlib.compressobj(wbits=-15)
        compressed = c.compress(data)+c.flush()
        payload = struct.pack("<H",len(compressed))+compressed
        row = dict(flags=4,expanded=len(data),compressed=len(payload),md5=hashlib.md5(data).hexdigest())
        return data,payload,row
    def test_decoding(self):
        data,payload,row = self.fixture()
        self.assertEqual(decode_member(payload,row),data)
        self.assertEqual(topology(data)["ecu_groups"],1)
        self.assertEqual(topology(data)["unique_document_references"],1)
    def test_integrity(self):
        _,payload,row = self.fixture()
        with self.assertRaises(ValueError):
            decode_member(payload,dict(row,md5="0"*32))
        with self.assertRaises(ValueError):
            decode_member(payload[:-1],row)
    def test_wrong_encoding(self):
        _,payload,row = self.fixture()
        with self.assertRaises(ValueError):
            decode_member(payload,dict(row,flags=12))
    def test_no_guess(self):
        with self.assertRaises(ValueError):
            topology(b'<Vehicle TCOM="67" vehTypeCode="X95"/>')
    def test_entity_rejected(self):
        with self.assertRaises(ValueError):
            topology(b'<!DOCTYPE a><Vehicle TCOM="67" vehTypeCode="X65"/>')
    def test_header_bounds(self):
        with self.assertRaises(ValueError):
            header_index(b"ISc(")
        raw = bytearray(256)
        struct.pack_into("<5I",raw,0,0x28635349,0x02000640,0,20,48)
        struct.pack_into("<9I",raw,32,48,0,100,100,1,0,0,2,4)
        with self.assertRaises(ValueError):
            header_index(raw)

    def test_unnamed_records_are_not_active_definitions(self):
        desc, base = 20, 68
        start = base + 4
        strings = start + 2 * 87
        name = b"TCOM_067.Xml\0"
        raw = bytearray(strings + 1 + len(name))
        struct.pack_into("<5I",raw,0,0x28635349,0x02000640,0,desc,48)
        length = len(raw)-base
        struct.pack_into("<9I",raw,desc+12,48,0,length,length,1,0,0,2,4)
        struct.pack_into("<I",raw,base,strings-base)
        struct.pack_into("<H",raw,start,8)
        second = start + 87
        struct.pack_into("<H",raw,second,4)
        struct.pack_into("<I",raw,second+58,strings+1-base)
        raw[strings+1:] = name
        parsed = header_index(raw)
        self.assertEqual(parsed["unnamed_records"],1)
        self.assertEqual(set(parsed["selected"]),{"TCOM_067.Xml"})
        struct.pack_into("<H",raw,start,4)
        with self.assertRaises(ValueError):
            header_index(raw)
