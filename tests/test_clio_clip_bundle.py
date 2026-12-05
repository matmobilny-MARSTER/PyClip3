import copy
import json
import struct
import unittest
from tools.clio_clip_bundle import (V01_SHA, BQM_SHA, decode_bqm, import_bundle,
                                    candidate_faults, validate_bundle)
from tools.clio_clip_view import view_text


def fixture():
    return dict(schema_version=1, profile_id="239", module="abs", source_sha256=V01_SHA,
                dictionary_sha256=BQM_SHA, physical_identity_verified=False,
                labels={f"DF{i:03d}": f"Fikcyjna etykieta {i}" for i in range(14)})


def report():
    return {"vehicle_id": "test", "modules": [{"module_id": "abs", "records": [
        {"scan_state": "complete", "identity": {"clip": {"profile_id": "239",
         "definition_sha256": V01_SHA}}, "faults": [{"code": "DF001"}, {"code": "DF999"}]}]}]}


class BundleTests(unittest.TestCase):
    def test_roundtrip(self):
        self.assertEqual(import_bundle(json.dumps(fixture())), fixture())

    def test_metadata_rejected(self):
        for key, value in (("profile_id","37"), ("module","engine"), ("source_sha256","x"),
                           ("dictionary_sha256","x"), ("schema_version",True),
                           ("physical_identity_verified",True)):
            f=fixture()
            f[key]=value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_bundle(f)

    def test_label_count(self):
        f=fixture()
        f["labels"].pop("DF001")
        with self.assertRaises(ValueError):
            validate_bundle(f)

    def test_bad_labels(self):
        for value in ("", " ", "\x00", "x"*513, 1):
            f=fixture()
            f["labels"]["DF001"]=value
            with self.assertRaises(ValueError):
                validate_bundle(f)

    def test_duplicate_json(self):
        with self.assertRaises(ValueError):
            import_bundle('{"labels":{},"labels":{}}')

    def test_candidate(self):
        result=candidate_faults(fixture(), report())
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["code"],"DF001")
        self.assertFalse(result[0]["physical_identity_verified"])

    def test_other_module(self):
        r=report()
        r["modules"][0]["module_id"]="engine"
        self.assertEqual(candidate_faults(fixture(),r),[])

    def test_other_identity(self):
        for clip in ({}, {"profile_id":"239"}, {"profile_id":"37","definition_sha256":V01_SHA}):
            r=report()
            r["modules"][0]["records"][0]["identity"]["clip"]=clip
            self.assertEqual(candidate_faults(fixture(),r),[])

    def test_synthetic_and_missing(self):
        self.assertEqual(candidate_faults(fixture(),report(),True),[])
        self.assertEqual(candidate_faults(fixture(),None),[])
        r=report()
        r["vehicle_id"]="DEMO-SYNTHETIC"
        self.assertEqual(candidate_faults(fixture(),r),[])

    def test_ambiguous(self):
        r=report()
        r["modules"][0]["records"].append(copy.deepcopy(r["modules"][0]["records"][0]))
        self.assertEqual(candidate_faults(fixture(),r),[])

    def test_nonresponse(self):
        r=report()
        r["modules"][0]["records"][0]["scan_state"]="no_response"
        self.assertEqual(candidate_faults(fixture(),r),[])

    def test_view(self):
        self.assertIn("Fikcyjna etykieta 1",view_text(fixture(),"DF001",None))
        self.assertIn("Brak w tej definicji",view_text(fixture(),"DF999",None))
        with self.assertRaises(ValueError):
            view_text(fixture(),"P0001",None)

    def test_bqm_small_fixture(self):
        raw=bytearray(160)
        struct.pack_into("<I",raw,20,0)
        struct.pack_into("<I",raw,24,64)
        struct.pack_into("<I",raw,56,78)
        struct.pack_into("<III",raw,64,100,2,1)
        raw[76:78]="K".encode("utf-16-le")
        raw[100:104]="OK".encode("utf-16-le")
        self.assertEqual(decode_bqm(bytes(raw)),{"K":"OK"})
        for pos in range(0,len(raw),2):
            word=int.from_bytes(raw[pos:pos+2],"little") ^ ((pos&65535)^0x5555)
            raw[pos:pos+2]=word.to_bytes(2,"little")
        self.assertEqual(decode_bqm(bytes(raw)),{"K":"OK"})

    def test_bqm_bounds(self):
        for raw in (b"", b"\0"*32, b"\xff"*128):
            with self.assertRaises(ValueError):
                decode_bqm(raw)
