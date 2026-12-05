import io
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from tools.check_apk_content import inspect_apk, REQUIRED, PRIVATE, RUNTIME


def bundle(names):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for name in names:
            member = tarfile.TarInfo(name)
            member.size = 1
            archive.addfile(member, io.BytesIO(b"x"))
    return out.getvalue()


class ApkInventoryTests(unittest.TestCase):
    def apk(self, app=None, runtime=None, extras=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)/"test.apk"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(PRIVATE, bundle(sorted(REQUIRED) if app is None else app))
            archive.writestr(RUNTIME, bundle(["runtime/module.pyc"] if runtime is None else runtime))
            for name in extras or []:
                archive.writestr(name, b"x")
        return path

    def test_valid(self):
        result = inspect_apk(self.apk())
        self.assertEqual(result["app_files"], len(REQUIRED))
        self.assertEqual(result["runtime_files"], 1)

    def test_missing_app_module(self):
        with self.assertRaises(ValueError):
            inspect_apk(self.apk(app=sorted(REQUIRED-{"main.pyc"})))

    def test_unexpected_json(self):
        with self.assertRaises(ValueError):
            inspect_apk(self.apk(app=sorted(REQUIRED)+["profiles/private.json"]))

    def test_lab_excluded(self):
        for name in ("tools/virtual_ecu/elm_sim.pyc", "tools/virtual_session.pyc"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                inspect_apk(self.apk(app=sorted(REQUIRED)+[name]))

    def test_oem_excluded(self):
        for name in ("assets/DiagOnCan_PL.BQM", "assets/data2.cab"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                inspect_apk(self.apk(extras=[name]))

    def test_runtime_excluded(self):
        with self.assertRaises(ValueError):
            inspect_apk(self.apk(runtime=["runtime/legacy.v01"]))

    def test_duplicate_tar_member(self):
        with self.assertRaises(ValueError):
            inspect_apk(self.apk(app=sorted(REQUIRED)+["main.pyc"]))

    def test_traversal(self):
        with self.assertRaises(ValueError):
            inspect_apk(self.apk(runtime=["../outside.pyc"]))

    def test_empty_runtime(self):
        with self.assertRaises(ValueError):
            inspect_apk(self.apk(runtime=[]))
