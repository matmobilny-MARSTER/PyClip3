[app]
title = MAT OBD2
package.name = matobd2
package.domain = org.matdiagnostic
source.dir = .
source.include_exts = py,json,gz
source.exclude_dirs = tests,smoke,docs,bin,demo,android_src,.git,.github,.buildozer,__pycache__
source.exclude_patterns = tools/virtual_ecu/*,tools/virtual_ecu/**
version = 0.2.4
android.numeric_version = 1028206
requirements = python3,kivy==2.3.1,pyjnius,chardet==5.2.0
orientation = portrait
fullscreen = 0
android.api = 36
android.skip_update = True
android.minapi = 28
android.ndk_api = 28
android.ndk = 28c
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = False
android.meta_data = surface.transparent=0
android.permissions = BLUETOOTH, BLUETOOTH_CONNECT, VIBRATE
android.add_src = android_src
android.gradle_dependencies = com.github.mik3y:usb-serial-for-android:3.8.1, androidx.core:core:1.13.1
android.release_artifact = apk
android.add_gradle_repositories = maven { url 'https://jitpack.io' }
android.enable_androidx = True
p4a.branch = v2026.05.09
p4a.bootstrap = sdl2
p4a.hook = %(source.dir)s/tools/p4a_runtime_fix.py

[buildozer]
log_level = 2
warn_on_root = 1
