"""Narrow Android runtime fixes applied before packaging; no Lint exclusions."""
from pathlib import Path
import re


def patch_generated_runtime(dist):
    dist = Path(dist)
    manifest = dist / "src/main/AndroidManifest.xml"
    activity = dist / "src/main/java/org/kivy/android/PythonActivity.java"
    text = manifest.read_text(encoding="utf-8")
    # AGP selects debuggability by build type; avoid a hardcoded manifest flag.
    text, count = re.subn(r'\bandroid:debuggable="(?:true|false)"', "", text)
    if count > 1:
        raise ValueError("Unexpected manifest: multiple debug attributes")
    manifest.write_text(text, encoding="utf-8")
    java = activity.read_text(encoding="utf-8")
    old, new = 'PowerManager.SCREEN_BRIGHT_WAKE_LOCK, "Screen On"', 'PowerManager.SCREEN_BRIGHT_WAKE_LOCK, "MATOBD2:ScreenOn"'
    if java.count(old) == 1:
        java = java.replace(old, new)
        activity.write_text(java, encoding="utf-8")
    elif java.count(new) != 1:
        raise ValueError("Unexpected PythonActivity wakelock implementation")


def after_apk_build(toolchain):
    patch_generated_runtime(toolchain._dist.dist_dir)
