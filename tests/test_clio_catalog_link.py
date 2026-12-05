import json
import unittest
from tools.clio_db_catalog import identification_key
from tools.clio_catalog_link import decode_catalog, report_links, link_text

IDENT = {"DiagVersion":"24","Supplier":"01","Soft":"ABCD","Version":"1000"}
def example():
    counts = dict(data=1, dtc=0, request=1, autoident=1, scaled=0, list=0)
    return dict(schema_version=1, platform="X65", kind="local_xml_inventory",
                read_only=True, vehicle_match="unverified", index_sha256="a"*64,
                targets=1, explicit_x65_targets=1, unreadable_targets=0,
                totals=counts.copy(), unique_files=[dict(sha256="b"*64,
                xml_elements=counts.copy(), identity_keys=[identification_key(IDENT)])])
def report(identity, state="complete"):
    return {"modules":[{"module_id":"engine","records":[{"ecu_id":"sim-engine",
            "scan_state":state,"identity":identity}]}]}

class LinkTests(unittest.TestCase):
    def test_exact(self):
        catalog = decode_catalog(json.dumps(example()))
        link = report_links(report({"ddt": IDENT}), catalog)[0]
        self.assertEqual(link["status"], "unique_candidate")
        self.assertEqual(link["candidate_count"], 1)
        self.assertNotIn("b"*64, link_text(report({"ddt": IDENT}), catalog))
    def test_no_guess_from_clip(self):
        link = report_links(report({"family":"5NR","program":"24","vdiag":"04"}), example())[0]
        self.assertEqual(link["status"], "incomplete_or_invalid")
    def test_no_response_and_demo(self):
        self.assertEqual(report_links(report({"ddt":IDENT},"no_response"),example())[0]["status"],
                         "not_responding")
        self.assertEqual(report_links(report({"ddt":IDENT}),example(),True)[0]["status"],"synthetic")
    def test_invalid_totals(self):
        raw = example()
        raw["totals"]["data"] = 2
        with self.assertRaises(ValueError):
            decode_catalog(json.dumps(raw))
    def test_duplicate_definition(self):
        raw = example()
        raw["targets"] = raw["explicit_x65_targets"] = 2
        raw["unique_files"].append(raw["unique_files"][0].copy())
        with self.assertRaises(ValueError):
            decode_catalog(json.dumps(raw))
    def test_ambiguous(self):
        raw = example()
        raw["targets"] = raw["explicit_x65_targets"] = 2
        raw["unique_files"].append(dict(raw["unique_files"][0],sha256="c"*64))
        raw["totals"] = {k:v*2 for k,v in raw["totals"].items()}
        self.assertEqual(report_links(report({"ddt":IDENT}),raw)[0]["status"],"ambiguous")
    def test_incomplete(self):
        raw = example()
        raw["targets"] = raw["explicit_x65_targets"] = 2
        raw["unreadable_targets"] = 1
        self.assertEqual(report_links(report({"ddt":IDENT}),raw)[0]["status"],"incomplete_catalog")
    def test_duplicate_json_key(self):
        with self.assertRaises(ValueError):
            decode_catalog('{"schema_version":1,"schema_version":1}')
