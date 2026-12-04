import unittest
from decimal import Decimal
from tools.clio_ddt_scale import scale_integer, scale_definition

class ScaleTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(scale_integer(42,{}),dict(value="42",unit=None,status="arithmetic_only"))
    def test_order(self):
        result = scale_integer(20,{"Step":"2","Offset":"6","DivideBy":"4","Unit":"fixture"})
        self.assertEqual(Decimal(result["value"]),Decimal("11.5"))
        self.assertEqual(result["unit"],"fixture")
    def test_whitespace_and_signed(self):
        self.assertEqual(Decimal(scale_integer(-2,{"Step":" .5 "})["value"]),Decimal("-1"))
    def test_no_unit_guess(self):
        self.assertIsNone(scale_integer(0,{"Format":"0.00","Unit":" "})["unit"])
    def test_invalid_coefficient(self):
        for value in ("nan","inf","1/2","1,5","1e999",True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                scale_definition({"Step":value})
    def test_zero_divisor(self):
        with self.assertRaises(ValueError):
            scale_integer(1,{"DivideBy":"0"})
    def test_bad_integer(self):
        for value in (True,1.0,"1",None,2**64):
            with self.subTest(value=value), self.assertRaises(ValueError):
                scale_integer(value,{})
    def test_unrecognized_fields(self):
        with self.assertRaises(ValueError):
            scale_definition({"Expression":"raw"})
    def test_magnitude(self):
        with self.assertRaises(ValueError):
            scale_integer(2**63,{"Step":"1e100"})
