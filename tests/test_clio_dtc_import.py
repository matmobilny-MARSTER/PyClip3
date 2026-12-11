import copy
import hashlib
import json
import unittest
from tools.clio_dtc_import import decode_index, association, index_text

D = "a"*64
IDENT = dict(DiagVersion="01", Supplier="02", Soft="03", Version="04")
KEY = hashlib.sha256(b"01|02|03|04").hexdigest()
COUNTS = dict(data=2, dtc=1, request=1, autoident=1, scaled=0, list=0)


def fixture():
    return dict(schema_version=1, definition_sha256=D, identity_verified=False,
                code_domain="ddt_raw_decimal", df_mapping="unverified", read_only=True,
                records={"10":dict(raw_ddt_id=10, source_label_present=True,
                                   context_declared=True, context_reference_found=True)})


def catalog():
    return dict(schema_version=1, platform="X65", kind="local_xml_inventory",
                read_only=True, vehicle_match="unverified", index_sha256="b"*64,
                targets=1, explicit_x65_targets=1, unreadable_targets=0,
                totals=dict(COUNTS), unique_files=[dict(sha256=D, xml_elements=dict(COUNTS),
                                                       identity_keys=[KEY])])


def report():
    return dict(vehicle_id="test", modules=[dict(module_id="engine", records=[
        dict(ecu_id="test", scan_state="complete", identity=dict(ddt=dict(IDENT)))])])


class DtcImportTests(unittest.TestCase):
    def index(self):
        return decode_index(json.dumps(fixture()))

    def test_roundtrip(self):
        self.assertIn(10, self.index()["records"])
        self.assertIn("ID DDT: 10", index_text(self.index(), "10"))

    def test_unknown_not_clear(self):
        self.assertIn("nie oznacza braku usterki", index_text(self.index(), "11"))

    def test_reject_domain(self):
        for key, value in (("df_mapping","verified"), ("identity_verified",True),
                           ("read_only",False), ("schema_version",True), ("definition_sha256","x")):
            raw=fixture()
            raw[key]=value
            with self.subTest(key=key), self.assertRaises(ValueError):
                decode_index(json.dumps(raw))

    def test_reject_alias(self):
        raw=fixture()
        raw["records"]["010"]=raw["records"].pop("10")
        with self.assertRaises(ValueError):
            decode_index(json.dumps(raw))

    def test_reject_wrong_id(self):
        raw=fixture()
        raw["records"]["10"]["raw_ddt_id"]=11
        with self.assertRaises(ValueError):
            decode_index(json.dumps(raw))

    def test_reject_flag_type(self):
        raw=fixture()
        raw["records"]["10"]["context_declared"]=1
        with self.assertRaises(ValueError):
            decode_index(json.dumps(raw))

    def test_reject_inconsistent_reference(self):
        raw=fixture()
        raw["records"]["10"]["context_declared"]=False
        with self.assertRaises(ValueError):
            decode_index(json.dumps(raw))

    def test_reject_extra_payload(self):
        raw=fixture()
        raw["records"]["10"]["label"]="untrusted payload"
        with self.assertRaises(ValueError):
            decode_index(json.dumps(raw))

    def test_reject_duplicate_json(self):
        with self.assertRaises(ValueError):
            decode_index('{"records":{},"records":{}}')

    def test_exact_candidate(self):
        self.assertEqual(association(self.index(), report(), catalog())["status"], "unique_candidate")
        self.assertIn("nie potwierdzają fizycznej", index_text(self.index(), "10", report(), catalog()))

    def test_synthetic(self):
        self.assertEqual(association(self.index(), report(), catalog(), True)["status"], "synthetic")
        r=report()
        r["vehicle_id"]="DEMO-SYNTHETIC"
        self.assertEqual(association(self.index(), r, catalog())["status"], "synthetic")

    def test_no_catalog_or_report(self):
        self.assertEqual(association(self.index(), report(), None)["status"], "no_catalog")
        self.assertEqual(association(self.index(), None, catalog())["status"], "no_report")

    def test_hash_missing(self):
        c=catalog()
        c["unique_files"][0]["sha256"]="c"*64
        self.assertEqual(association(self.index(), report(), c)["status"], "definition_not_in_catalog")

    def test_count_mismatch(self):
        c=catalog()
        c["unique_files"][0]["xml_elements"]["dtc"]=2
        c["totals"]["dtc"]=2
        self.assertEqual(association(self.index(), report(), c)["status"], "count_mismatch")

    def test_incomplete(self):
        c=catalog()
        c.update(targets=2,explicit_x65_targets=2,unreadable_targets=1)
        self.assertEqual(association(self.index(), report(), c)["status"], "incomplete_catalog")

    def test_nonresponse(self):
        r=report()
        r["modules"][0]["records"][0]["scan_state"]="no_response"
        self.assertEqual(association(self.index(), r, catalog())["status"], "no_unique_match")

    def test_ambiguous_definition(self):
        c=catalog()
        extra=copy.deepcopy(c["unique_files"][0])
        extra["sha256"]="c"*64
        c["unique_files"].append(extra)
        c.update(targets=2,explicit_x65_targets=2,totals={k:v*2 for k,v in COUNTS.items()})
        self.assertEqual(association(self.index(), report(), c)["status"], "no_unique_match")

    def test_multiple_records(self):
        r=report()
        r["modules"][0]["records"].append(copy.deepcopy(r["modules"][0]["records"][0]))
        self.assertEqual(association(self.index(), r, catalog())["status"], "multiple_records")

    def test_no_df_lookup(self):
        with self.assertRaises(ValueError):
            index_text(self.index(), "DF010")
