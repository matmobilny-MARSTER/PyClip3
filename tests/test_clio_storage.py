import tempfile
import unittest
from tools.clio_storage import decode_session, save_last, load_last
from test_clio_full_report import session

class StorageTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            s = session()
            save_last(d, s)
            self.assertEqual(load_last(d), s)

    def test_demo_cannot_replace(self):
        with tempfile.TemporaryDirectory() as d:
            s = session()
            save_last(d, s)
            with self.assertRaises(ValueError):
                save_last(d, dict(s, synthetic=True))
            self.assertEqual(load_last(d), s)

    def test_duplicate_key(self):
        with self.assertRaises(ValueError):
            decode_session('{"a":1,"a":2}')

    def test_nonfinite(self):
        with self.assertRaises(ValueError):
            decode_session('{"a":NaN}')

    def test_size_bytes(self):
        with self.assertRaises(ValueError):
            decode_session('{"a":"' + 'ą'*300000 + '"}')

    def test_missing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                load_last(d)
