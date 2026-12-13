import tempfile
import unittest
from pathlib import Path
from tools.p4a_runtime_fix import patch_generated_runtime


class RuntimePatchTests(unittest.TestCase):
    def test_narrow_idempotent_patch(self):
        with tempfile.TemporaryDirectory() as root:
            manifest = Path(root) / "src/main/AndroidManifest.xml"
            activity = Path(root) / "src/main/java/org/kivy/android/PythonActivity.java"
            activity.parent.mkdir(parents=True)
            manifest.write_text('<application android:debuggable="true" android:allowBackup="false"/>')
            activity.write_text(
                'import android.os.PowerManager;\n    private PowerManager.WakeLock mWakeLock = null;\n'
                '                if (mActivity.mMetaData.getInt("surface.transparent") != 0) {\n'
            )
            patch_generated_runtime(root)
            patch_generated_runtime(root)
            self.assertNotIn("debuggable", manifest.read_text())
            self.assertIn('android:allowBackup="false"', manifest.read_text())
            self.assertNotIn("PowerManager", activity.read_text())
            self.assertEqual(activity.read_text().count("mActivity.mMetaData != null"), 1)
            self.assertIn('android:enableOnBackInvokedCallback="true"', manifest.read_text())
