import unittest
from contextlib import nullcontext
from unittest.mock import Mock, patch
from tools.uch_comfort import apply_comfort, eligible, state, UCH_DIGEST
from tools.virtual_ecu.elm_sim import kwp_frames
from tools.renault_diagnostics import RenaultDiagnostics

# Synthetic C9F identity. The observed 00 32 31 supplier must not enable writes.
ID = bytes.fromhex("6180820023404504433946000000000000040007000000000000")
OTHER = ID[:8] + bytes.fromhex("003231") + ID[11:]


class ComfortTests(unittest.TestCase):
    def setUp(self):
        self.e = Mock()
        self.e.console.connection_id = 1
        self.e.transport_session.return_value = nullcontext()
        self.e.connect_ecu.return_value = ID
        self.write = self.e.console.transport.setComfort
        self.write.return_value = kwp_frames("7B D0", "26")
        self.before = bytes.fromhex("61D0000000")
        self.snap = dict(profile=UCH_DIGEST, link=1, config_hex=self.before.hex(), ecu_hex=ID.hex())
        self.backup = Mock()

    def test_supplier_mismatch(self):
        self.assertFalse(eligible(OTHER))
        self.e.connect_ecu.return_value = OTHER
        with self.assertRaises(ValueError):
            apply_comfort(self.e, self.snap, "extra_wipe", True, self.backup)
        self.write.assert_not_called()

    @patch("tools.uch_comfort.sleep")
    def test_both_directions(self, _):
        for key, raw in [("courtesy_light", "61D0008000"), ("extra_wipe", "61D0080000")]:
            for enable in (True, False):
                pair = [self.before, bytes.fromhex(raw)]
                if not enable:
                    pair.reverse()
                self.e.request.side_effect = pair
                self.snap.update(config_hex=pair[0].hex())
                result = apply_comfort(self.e, self.snap, key, enable, self.backup)
                self.assertEqual(state(bytes.fromhex(result), key), enable)
                self.write.assert_called_with(key, enable)
        self.assertEqual(self.backup.call_count, 4)

    def test_backup_failure(self):
        self.e.request.return_value = self.before
        self.backup.side_effect = OSError("no space")
        with self.assertRaises(OSError):
            apply_comfort(self.e, self.snap, "extra_wipe", True, self.backup)
        self.write.assert_not_called()

    @patch("tools.uch_comfort.sleep")
    def test_extra_bit_changed(self, _):
        self.e.request.side_effect = [self.before, bytes.fromhex("61D0088000")]
        with self.assertRaisesRegex(ValueError, "niepewny"):
            apply_comfort(self.e, self.snap, "extra_wipe", True, self.backup)
        self.write.assert_called_once()

    def test_stale_data(self):
        self.e.request.return_value = bytes.fromhex("61D0008000")
        with self.assertRaises(ValueError):
            apply_comfort(self.e, self.snap, "extra_wipe", True, self.backup)
        self.write.assert_not_called()

    def test_full_scan_over_three(self):
        index = Mock()
        index.candidates.return_value = ["profile"]
        index.profiles.return_value = []
        index.read_plans.return_value = [(f"21A{i}", "Data") for i in range(8)] + [("2181","VIN")]
        index.decode.return_value = [{"name":"a","value":2,"unit":None}]
        engine = RenaultDiagnostics(Mock(), index)
        engine.connect_ecu = Mock(return_value=bytes.fromhex("6180") + bytes(24))
        engine.read_parameter = Mock(return_value=bytes(5))
        row = engine.read_module("engine", "7A", "full")
        self.assertEqual(row["decoded"], 8)
        self.assertEqual(engine.read_parameter.call_count, 8)
