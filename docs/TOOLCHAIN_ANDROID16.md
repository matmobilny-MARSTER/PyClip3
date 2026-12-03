# Android 16 — toolchain candidate and QA

## Reproduced local QA

- Source blobs: checker `06f7acaa32b91fb8e8f0a20a186274e36c01213e`, tests `54c5a2603e79ee53e0b3442ffe606a33f2222ba4` (both verified with git hash-object).
- `python -m unittest discover -s tests -v`: 7/7 PASS.
- Original APK SHA-256: `e4bdd6b34c49d5f586675e0dad56b5347c65f9c6b736fa29b0613d871fcf0795`.
- APK scan: 110/110 ARM64 ELF failed 16 KiB alignment; expected exit 1.

## Candidate build toolchain (not yet built)

- Android API 36; ARM64 only for first candidate.
- NDK r28c; JDK 17; Buildozer 1.6.0; python-for-android v2026.05.09 (AGP 8.11.0, Gradle 8.14.3, OpenSSL 3.x).
- Use Python version selected by the pinned p4a recipe initially. Do not retain upstream's explicit Python 3.8.10 pin. Verify Kivy and all optional dependency recipes together before choosing explicit Python and Kivy versions.
- Rebuild every native dependency. Do not patch ELF alignment flags in existing binaries.
- Audit Bluetooth permission handling and file picker behavior; do not remove permissions until their call sites have been reviewed.
- Verify archive alignment, APK signature and actual startup on both 4 KiB and 16 KiB Android 16 test systems. No ECU write tests; diagnostics simulation only.

References:
- https://developer.android.com/guide/practices/page-sizes
- https://python-for-android.readthedocs.io/en/v2026.05.09/quickstart.html
- https://github.com/kivy/python-for-android/releases/tag/v2026.05.09

## Blockers

Upstream license remains unconfirmed and the requested fork does not yet exist at the checked URL. No Android SDK/NDK build was performed; local git network access failed DNS resolution. This document describes a candidate configuration, not a successful build or proof of phone compatibility.
