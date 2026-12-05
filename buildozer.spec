[app]
title = MAT OBD2
package.name = matobd2
package.domain = org.matdiagnostic
source.dir = .
source.include_exts = py,json
source.exclude_patterns = tools/virtual_session.py,tools/check_apk_content.py
source.exclude_dirs = tools/virtual_ecu,tests,smoke,docs,bin,.git,.github,.buildozer,__pycache__
version = 0.1.9
requirements = python3,kivy==2.3.1,pyjnius,chardet==5.2.0
orientation = portrait
fullscreen = 0
android.api = 36
android.minapi = 28
android.ndk_api = 28
android.ndk = 28c
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = False
p4a.branch = v2026.05.09
p4a.bootstrap = sdl2

[buildozer]
log_level = 2
warn_on_root = 1
