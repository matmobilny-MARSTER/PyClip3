import unittest
from tools.clio_uch_inventory import build_inventory, CATALOG

def record(items=(), state="complete", ecu="simulated-uch", family="N3"):
    return dict(schema_version=1, scan_state=state, ecu_id=ecu,
                family=family, observations=list(items))

def obs(key="auto_lock", status="observed", value=True, evidence="synthetic fixture"):
    return dict(feature=key, status=status, value=value, evidence=evidence)

class UchInventoryTests(unittest.TestCase):
    def row(self, result, key="auto_lock"):
        return next(r for r in result["features"] if r["feature"] == key)

    def test_catalog(self):
        r = build_inventory(record())
        self.assertEqual(len(r["features"]), len(CATALOG))
        self.assertTrue(all(x["status"] == "unknown" for x in r["features"]))
        self.assertTrue(r["read_only"])

    def test_false_is_observed(self):
        self.assertIs(self.row(build_inventory(record([obs(value=False)])))["value"], False)

    def test_true(self):
        self.assertEqual(self.row(build_inventory(record([obs()])))["status"], "observed")

    def test_no_response(self):
        r = build_inventory(record(state="no_response", ecu=None))
        self.assertIsNone(r["family"])
        self.assertEqual(self.row(r)["status"], "unknown")

    def test_partial(self):
        r = build_inventory(record([obs()], state="partial"))
        self.assertEqual(self.row(r, "rain_sensor")["status"], "unknown")

    def test_explicit_unsupported(self):
        r = build_inventory(record([obs(status="unsupported", value=None)]))
        self.assertEqual(self.row(r)["status"], "unsupported")

    def test_unconfirmed_not_promoted(self):
        self.assertEqual(self.row(build_inventory(record()), "coming_home")["catalog_status"], "unconfirmed")

    def test_missing_evidence(self):
        with self.assertRaises(ValueError):
            build_inventory(record([obs(evidence=None)]))

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            build_inventory(record([obs(), obs()]))

    def test_unidentified(self):
        with self.assertRaises(ValueError):
            build_inventory(record([obs()], ecu=None))

    def test_inconsistent_state(self):
        with self.assertRaises(ValueError):
            build_inventory(record([obs()], state="no_response"))

    def test_unsupported_value(self):
        with self.assertRaises(ValueError):
            build_inventory(record([obs(status="unsupported", value=True)]))

    def test_invalid_type(self):
        with self.assertRaises(ValueError):
            build_inventory(record([obs(value=1)]))
