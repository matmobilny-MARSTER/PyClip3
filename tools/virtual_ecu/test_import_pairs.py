import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from import_pairs import convert, MAX_INPUT
from replay import Replay, MAX_SAMPLES

class ImportTests(unittest.TestCase):
    def test_normalization_and_replay(self):
        output, counts = convert("# synthetic\n01 0c\t410c0c80\n010C\t41 0C 25 80\n010D\tno data\n")
        self.assertEqual(counts, {"accepted": 3})
        cursor = Replay(json.loads(output)).cursor()
        self.assertEqual(cursor.next("010C"), "41 0C 0C 80")
        self.assertEqual(cursor.next("010C"), "41 0C 25 80")
        self.assertEqual(cursor.next("010D"), "NO DATA")

    def test_reject_unsupported_and_invalid(self):
        output, counts = convert("0902\t49 02 01\n04\t44\n010C\t41 0D 00\n010C\tprivate text\nunknown line\n010D\t41 0D 00\n")
        self.assertEqual(counts, {"accepted":1,"invalid_response":2,"malformed":1,"unsupported":2})
        self.assertNotIn("private", output)
        self.assertNotIn("0902", output)
        self.assertEqual(len(json.loads(output)["samples"]), 1)

    def test_empty_and_bounds(self):
        for data in ("", "0902\t49 02 01", "x" * (MAX_INPUT + 1),
                     "010D\t410D00\n" * (MAX_SAMPLES + 1)):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                convert(data)

    def test_cli_no_overwrite_and_valid_output(self):
        script = Path(__file__).with_name("import_pairs.py")
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"source.tsv", Path(tmp)/"replay.json"
            src.write_text("0105\t41 05 7D\n", encoding="utf-8")
            cmd = [sys.executable, str(script), str(src), str(dst)]
            first = subprocess.run(cmd, capture_output=True, timeout=10)
            self.assertEqual(first.returncode, 0)
            self.assertEqual(Replay.load(dst).cursor().next("0105"), "41 05 7D")
            before = dst.read_bytes()
            self.assertEqual(subprocess.run(cmd, capture_output=True, timeout=10).returncode, 2)
            self.assertEqual(dst.read_bytes(), before)
            self.assertEqual(subprocess.run([sys.executable,str(script),str(src),str(src)],
                                            capture_output=True, timeout=10).returncode, 2)
