import gzip
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from tools.definition_index import DefinitionIndex, build_index, layout

INDEX = """<Index><Target href="fixture.xml"><Projects><X65/></Projects>
<AutoIdent DiagVersion="04" Supplier="10" Soft="0025" Version="01"/>
</Target><Target href="missing.xml"><Project>X99</Project></Target></Index>"""
XML = """<ECU xmlns="urn:fixture">
<AutoIdent DiagVersion="04" Supplier="10" Soft="0025" Version="01"/>
<AutoIdent DiagVersion="no-match"/>
<Datas>
  <Data Name="Pressure"><Bits count="16" signed="1"><Scaled Step="2"
   Offset="10" DivideBy="2" Unit="kPa"/></Bits></Data>
  <Data Name="Doors"><Bits count="2"><List><Item Value="2" Text="closed"/></List></Bits></Data>
  <Data Name="Counter"><Bits count="16"/></Data>
  <Data Name="Text"><Bytes count="2" ascii="1"/></Data>
</Datas>
<Requests Endian="Big">
  <Request Name="Read values"><Sent><SentBytes>2101</SentBytes></Sent>
    <Received MinBytes="9"><ReplyBytes>610100000000004141</ReplyBytes>
      <DataItem Name="Pressure" FirstByte="3"/>
      <DataItem Name="Doors" FirstByte="5" BitOffset="2"/>
      <DataItem Name="Counter" FirstByte="6" Endian="Little"/>
      <DataItem Name="Text" FirstByte="8"/>
    </Received></Request>
  <Request Name="Write values"><Sent><SentBytes>2E1000</SentBytes></Sent>
    <Received MinBytes="3"><DataItem Name="Doors" FirstByte="3"/></Received></Request>
</Requests>
<Device Name="Fault example" DTC="4198"/>
</ECU>"""


class DefinitionIndexTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "eculist.xml").write_text(INDEX, encoding="utf-8")
        (self.root / "fixture.xml").write_text(XML, encoding="utf-8")
        self.index = DefinitionIndex(self.root / "catalogue.sqlite")
        self.counts = build_index(self.root, self.root / "eculist.xml", self.index.path)
        self.profile = self.index.profiles()[0][0]

    def test_inventory_and_private_search(self):
        self.assertEqual(self.counts, {"profiles": 1, "parameters": 4,
                                      "requests": 2, "faults": 1, "identities": 2})
        self.assertEqual(self.index.search("faults", "4198")[0][:3],
                         ("4198", "Fault example", "DDT"))
        self.assertEqual(self.index.search("requests", "2101")[0][0], "Read values")
        self.assertEqual(self.index.search("parameters", "PRESS")[0][0], "Pressure")

    def test_default_and_fractional_widths_in_ddt(self):
        default = ET.fromstring('<Data><Bits><Scaled Unit="V"/></Bits></Data>')
        self.assertEqual(layout(default)["bits"], 8)
        self.assertEqual(layout(default)["scale"]["Unit"], "V")
        fractional = ET.fromstring('<Data><Bytes count="1,5"/></Data>')
        self.assertEqual(layout(fractional)["bits"], 12)
        oversized = ET.fromstring('<Data><Bytes count="917"/></Data>')
        self.assertEqual(layout(oversized)["bits"], 7336)

    def test_exact_recorded_ddt_identity(self):
        identity = {"DiagVersion": "04", "Supplier": "10", "Soft": "0025", "Version": "01"}
        self.assertEqual(self.index.candidates(identity), [self.profile])
        self.assertEqual(self.index.candidates({**identity, "Version": "02"}), [])
        self.assertEqual(self.index.candidates({"VDIAG": "04"}), [])

    def test_scale_signed_enumeration_byte_order_and_ascii(self):
        rows = self.index.decode(self.profile, "21 01",
                                 "2101\rBUS INIT: OK\r61 01 FF FE 20 34 12 4F 4B")
        self.assertEqual([row["value"] for row in rows], ["3", "closed", 0x1234, "OK"])
        self.assertEqual(rows[0]["unit"], "kPa")
        rows = self.index.decode(self.profile, "2101", "61 01 FF FE 10 34 12 4F 4B")
        self.assertIsNone(rows[1]["value"])
        self.assertEqual(rows[1]["raw"], 1)

    def test_errors_and_incomplete_responses(self):
        cases = ("NO DATA", "", "7F 21 11", "61 01 22", "61 02 FF FE 20 34 12 4F 4B",
                 "61 01 XX FE 20 34 12 4F 4B", "61 01 FF FE 20 34 12 4F 4B\n61 01 00")
        for reply in cases:
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                self.index.decode(self.profile, "2101", reply)
        with self.assertRaises(ValueError):
            self.index.decode(self.profile, "2E1000", "6E 10 00")
        with self.assertRaises(ValueError):
            self.index.decode("missing", "2101", "61 01 FF FE 20 34 12 4F 4B")

    def test_gzip_import_and_failed_replacement(self):
        destination = DefinitionIndex(self.root / "installed.sqlite")
        payload = gzip.compress(self.index.path.read_bytes())
        self.assertEqual(destination.install(BytesIO(payload)), self.counts)
        with self.assertRaises((ValueError, OSError)):
            destination.install(BytesIO(b"invalid"))
        self.assertEqual(destination.counts(), self.counts)


if __name__ == "__main__":
    unittest.main()
