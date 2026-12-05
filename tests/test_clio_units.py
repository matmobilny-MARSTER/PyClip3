import unittest
from tools.clio_units import normalize_value
from tools.clio_report import summarize

def sample(key, unit, value, t=0, **extra):
    return dict(key=key, unit=unit, value=value, t_s=t, quality="valid",
                ecu_id="fixture-engine", source="fixture", **extra)

class UnitTests(unittest.TestCase):
    def test_exact_conversions(self):
        for key, unit, value, expected in (
            ("coolant_temperature","°F",212,100),
            ("intake_air_temperature","K",273.15,0),
            ("manifold_pressure","hPa",1013,101.3),
            ("manifold_pressure","mbar",1000,100),
            ("manifold_pressure","Pa",100000,100),
            ("manifold_pressure","bar",1,100),
            ("battery_voltage","mV",12400,12.4),
            ("engine_speed","r/min",800,800),
            ("lambda_upstream_voltage","mV",500,0.5)):
            with self.subTest(key=key, unit=unit):
                self.assertAlmostEqual(normalize_value(key,unit,value),expected)

    def test_never_guess_unit(self):
        for key, unit in (("coolant_temperature","F"),("throttle_position","ratio"),
                          ("battery_voltage","A"),("manifold_pressure",[])):
            with self.assertRaises(ValueError):
                normalize_value(key,unit,1)

    def test_invalid_values(self):
        for value in (True, float("nan"), float("inf"), 10**400, None, "12"):
            with self.assertRaises(ValueError):
                normalize_value("battery_voltage","V",value)

    def test_dedup_after_normalization(self):
        rows = [sample("manifold_pressure","kPa",100),
                sample("manifold_pressure","bar",1),
                sample("manifold_pressure","hPa",1020,1)]
        out = summarize(rows)
        series = out["series"][0]
        self.assertEqual(series["count"],2)
        self.assertEqual(series["mean"],101)
        self.assertEqual(series["input_units"],["bar","hPa","kPa"])

    def test_conflict_after_normalization(self):
        rows = [sample("battery_voltage","V",12),sample("battery_voltage","mV",13000)]
        out = summarize(rows)
        self.assertEqual(out["series"],[])
        self.assertEqual(out["rejected"]["conflicting_timestamp"],2)

    def test_provenance_and_rejection(self):
        rows = [sample("battery_voltage","mV",12000),sample("battery_voltage","V",10**400,1),
                sample("battery_voltage","A",12,2)]
        out = summarize(rows)
        self.assertEqual(out["series"][0]["input_units"],["mV"])
        self.assertEqual(out["rejected"],{"invalid_sample":1,"unit_mismatch":1})

    def test_converted_overflow(self):
        out = summarize([sample("manifold_pressure","bar",1e100)])
        self.assertEqual(out["rejected"],{"conversion_failed":1})
